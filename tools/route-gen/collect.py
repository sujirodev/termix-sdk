# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx>=0.27", "pyyaml>=6"]
# ///
"""Record which HTTP routes every supported Termix release serves.

    uv run tools/route-gen/collect.py [--cache DIR]

Writes spec/termix-route-versions.json, which tools/sdk-gen/generate.py uses
to pick the right route for each SDK operation per server version. To support
a new release, add its tag to TAGS (oldest first) and run this again.

A release's routes come from three places:

- `@openapi` blocks in the core source at that tag;
- plugins in the same tree (2.9.x, `plugins/<id>/`);
- plugin packages pinned by `docker/bundled-plugins.json` (26.x), each with
  its own `dist/openapi.json` and `dist/backend.js`.

For plugins, code wins over documentation: 2.9's `@openapi` blocks still name several
paths the server no longer serves, so a plugin's documented route only counts
under `/plugin-api/<id>`.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import io
import json
import re
import tarfile
import tempfile
import textwrap
from pathlib import Path
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "spec" / "termix-route-versions.json"
BASELINE_SPEC = ROOT / "spec" / "termix-openapi.json"

# Every stable release since the one the SDK was first generated from.
TAGS = [
    "release-2.8.0-tag",
    "release-2.9.0-tag",
    "release-2.9.1-tag",
    "release-2.9.2-tag",
    *(f"v26.10.{n}" for n in range(7)),
    *(f"v26.11.{n}" for n in range(4)),
    *(f"v26.12.{n}" for n in range(3)),
]

METHODS = "get|post|put|patch|delete"
ROUTE_RE = re.compile(rf"\.({METHODS})\(\s*[\"'`](/[^\"'`\s$]*)[\"'`]\s*,")

# Core routes without an @openapi block, and the file whose literal proves the
# route is there. Core literals don't show which router they hang off, so
# guessing from them alone gives false matches (`/status` is `/host/status`).
UNDOCUMENTED_CORE = {
    "PATCH /host/bulk-update": ("host-bulk-routes.ts", ("patch", "/bulk-update")),
}


def version_of(tag: str) -> str:
    return re.sub(r"^(release-|v)|-tag$", "", tag)


def route_key(method: str, path: str) -> str:
    path = re.sub(r":\w+|\{[^}]*\}", "{}", path)
    return f"{method.upper()} {path.rstrip('/') or '/'}"


def documented(source: str) -> set[str]:
    found: set[str] = set()
    for comment in re.findall(r"/\*\*(.*?)\*/", source, re.S):
        if "@openapi" not in comment:
            continue
        text = "\n".join(re.sub(r"^\s*\* ?", "", line) for line in comment.splitlines())
        block = re.split(r"\n@\w+", text.split("@openapi", 1)[1])[0]
        found |= documented_paths(yaml.safe_load(textwrap.dedent(block)))
    return found


def documented_paths(paths: Any) -> set[str]:
    return {
        route_key(method, path)
        for path, item in (paths or {}).items()
        if path.startswith("/") and isinstance(item, dict)
        for method in item
        if re.fullmatch(METHODS, method)
    }


def plugin_routes(plugin_id: str, source: str, docs: set[str]) -> set[str]:
    prefix = f"/plugin-api/{plugin_id}"
    code = {route_key(m, prefix + p) for m, p in ROUTE_RE.findall(source)}
    return code | {r for r in docs if r.split(" ", 1)[1].startswith(prefix)}


class Collector:
    def __init__(self, cache: Path) -> None:
        self.cache = cache
        self.http = httpx.Client(follow_redirects=True, timeout=120)

    def download(self, url: str, name: str) -> bytes:
        path = self.cache / name
        if not path.exists():
            response = self.http.get(url)
            response.raise_for_status()
            partial = path.with_name(path.name + ".part")
            partial.write_bytes(response.content)
            partial.replace(path)
        return path.read_bytes()

    def core(self, tag: str) -> tuple[set[str], list[dict[str, Any]]]:
        url = f"https://codeload.github.com/Termix-SSH/Termix/tar.gz/refs/tags/{tag}"
        routes: set[str] = set()
        plugin_source: dict[str, list[str]] = {}
        bundled: list[dict[str, Any]] = []
        with tarfile.open(fileobj=io.BytesIO(self.download(url, f"{tag}.tgz"))) as tar:
            for member in tar:
                name = member.name.split("/", 1)[-1]
                if name == "docker/bundled-plugins.json":
                    bundled = json.load(tar.extractfile(member))["plugins"]  # type: ignore[arg-type]
                plugin = re.match(r"plugins/([^/]+)/src/backend/", name)
                is_core = name.startswith("src/backend/") and "/tests/" not in name
                if not name.endswith(".ts") or name.endswith(".test.ts"):
                    continue
                if not (plugin or is_core):
                    continue
                source = tar.extractfile(member).read().decode("utf-8", "replace")  # type: ignore[union-attr]
                if plugin:
                    plugin_source.setdefault(plugin[1], []).append(source)
                else:
                    routes |= documented(source)
                    for route, (file, literal) in UNDOCUMENTED_CORE.items():
                        if name.endswith("/" + file) and literal in ROUTE_RE.findall(source):
                            routes.add(route)
        for plugin_id, sources in plugin_source.items():
            text = "\n".join(sources)
            routes |= plugin_routes(plugin_id, text, documented(text))
        return routes, [p for p in bundled if p.get("url")]

    def package(self, plugin: dict[str, Any]) -> set[str]:
        data = self.download(plugin["url"], plugin["url"].rsplit("/", 1)[1])
        if hashlib.sha256(data).hexdigest() != plugin["sha256"]:
            print(f"warning: {plugin['url']} does not match its pinned sha256")
        docs: set[str] = set()
        source = ""
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            for member in tar:
                name = member.name.removeprefix("./")
                if name == "dist/openapi.json":
                    docs = documented_paths(json.load(tar.extractfile(member))["paths"])  # type: ignore[arg-type]
                elif re.fullmatch(r"dist/backend[^/]*\.js", name):
                    source += tar.extractfile(member).read().decode("utf-8", "replace")  # type: ignore[union-attr]
        return plugin_routes(plugin["id"], source, docs)


def baseline_routes() -> set[str]:
    """2.8.0 has a full mined spec; it beats anything recovered here."""
    return documented_paths(json.loads(BASELINE_SPEC.read_text(encoding="utf-8"))["paths"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    cache = parser.parse_args().cache or Path(tempfile.gettempdir()) / "termix-route-gen"
    cache.mkdir(parents=True, exist_ok=True)
    collector = Collector(cache)

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        cores = list(pool.map(collector.core, TAGS))
        pinned = {p["url"]: p for _, plugins in cores for p in plugins}
        packages = dict(zip(pinned, pool.map(collector.package, pinned.values())))

    served: dict[str, list[int]] = {}
    for index, (routes, plugins) in enumerate(cores):
        if index == 0:
            routes = baseline_routes()
        for route in routes.union(*(packages[p["url"]] for p in plugins)):
            served.setdefault(route, []).append(index)
        print(f"{version_of(TAGS[index])}: {len(plugins)} plugin packages")

    versions = [version_of(tag) for tag in TAGS]
    document = {
        "_comment": (
            "Generated by tools/route-gen/collect.py. Do not edit by hand. "
            "One digit per entry of `versions`: 1 if that release serves the route."
        ),
        "versions": versions,
        "routes": {
            route: "".join("1" if i in served[route] else "0" for i in range(len(TAGS)))
            for route in sorted(served, key=lambda r: (r.split(" ")[1], r))
        },
    }
    OUT.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(served)} routes, {len(TAGS)} versions")


if __name__ == "__main__":
    main()
