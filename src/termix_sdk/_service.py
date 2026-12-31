# Adapted from stripe-python (stripe/_stripe_service.py), MIT License,
# Copyright (c) 2010-2018 Stripe. See NOTICE for the full license text.
"""Base class every generated resource module subclasses.

A generated method looks roughly like:

    def retrieve(self, id: int, *, options: RequestOptions | None = None) -> Host:
        response = self._request("GET", f"/host/db/host/{id}", options=options)
        return Host.construct_from(response.data if response else None, last_response=response)

An operation whose route differs between Termix releases also passes
`operation` and `path_args`; the route is then looked up for the server's
version (see _versioning.py) and `method`/`path` are only the 2.8 ones.

`_request`/`_request_stream` do not convert the response into a model —
that's the generated method's job, since only it knows which model class
the endpoint's 200 response maps to (see docs/sdk-plan.md section 8).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Mapping
from typing import Any, ClassVar

from ._api_requestor import APIRequestor, AsyncAPIRequestor
from ._request_options import RequestOptions
from ._response import AsyncTermixStreamResponse, SSEEvent, TermixResponse, TermixStreamResponse
from ._versioning import resolve_call

# Since 2.9 the main service serves every route that moved.
MOVED_SERVICE = "database"


class TermixService:
    # Overridden by every generated subclass with the Termix backend
    # service (and therefore base URL) its paths live on — "database",
    # "metrics", "file-manager", etc. `None` is only valid for a subclass
    # that itself has no directly-requestable paths (a pure grouping class).
    service: ClassVar[str | None] = None

    def __init__(self, requestor: APIRequestor) -> None:
        self._requestor = requestor

    def _request(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        json_body: Any | None = None,
        files: Mapping[str, Any] | None = None,
        raw_body: bytes | None = None,
        options: RequestOptions | None = None,
        operation: str | None = None,
        path_args: Mapping[str, str] | None = None,
    ) -> TermixResponse | None:
        service = self.service
        unwrap = None
        if operation is not None:
            call = resolve_call(
                operation, self._requestor.server_version(), path_args or {}, query, json_body
            )
            method, path, query, json_body = call.http_method, call.path, call.query, call.json_body
            unwrap = call.unwrap
            if call.moved:
                service = MOVED_SERVICE
        response = self._requestor.request(
            method,
            path,
            service=service,
            query=query,
            json_body=json_body,
            files=files,
            raw_body=raw_body,
            options=options,
        )
        if unwrap is not None and response is not None and isinstance(response.data, dict):
            response.data = response.data.get(unwrap)
        return response

    def _request_stream(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        json_body: Any | None = None,
        options: RequestOptions | None = None,
        operation: str | None = None,
        path_args: Mapping[str, str] | None = None,
    ) -> TermixStreamResponse:
        service = self.service
        if operation is not None:
            call = resolve_call(
                operation, self._requestor.server_version(), path_args or {}, query, json_body
            )
            method, path, query, json_body = call.http_method, call.path, call.query, call.json_body
            if call.moved:
                service = MOVED_SERVICE
        return self._requestor.request_stream(
            method,
            path,
            service=service,
            query=query,
            json_body=json_body,
            options=options,
        )

    def _request_sse(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        json_body: Any | None = None,
        options: RequestOptions | None = None,
        operation: str | None = None,
        path_args: Mapping[str, str] | None = None,
    ) -> Iterator[SSEEvent]:
        service = self.service
        if operation is not None:
            call = resolve_call(
                operation, self._requestor.server_version(), path_args or {}, query, json_body
            )
            method, path, query, json_body = call.http_method, call.path, call.query, call.json_body
            if call.moved:
                service = MOVED_SERVICE
        return self._requestor.request_sse(
            method,
            path,
            service=service,
            query=query,
            json_body=json_body,
            options=options,
        )


class AsyncTermixService:
    service: ClassVar[str | None] = None

    def __init__(self, requestor: AsyncAPIRequestor) -> None:
        self._requestor = requestor

    async def _request(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        json_body: Any | None = None,
        files: Mapping[str, Any] | None = None,
        raw_body: bytes | None = None,
        options: RequestOptions | None = None,
        operation: str | None = None,
        path_args: Mapping[str, str] | None = None,
    ) -> TermixResponse | None:
        service = self.service
        unwrap = None
        if operation is not None:
            call = resolve_call(
                operation, await self._requestor.server_version(), path_args or {}, query, json_body
            )
            method, path, query, json_body = call.http_method, call.path, call.query, call.json_body
            unwrap = call.unwrap
            if call.moved:
                service = MOVED_SERVICE
        response = await self._requestor.request(
            method,
            path,
            service=service,
            query=query,
            json_body=json_body,
            files=files,
            raw_body=raw_body,
            options=options,
        )
        if unwrap is not None and response is not None and isinstance(response.data, dict):
            response.data = response.data.get(unwrap)
        return response

    async def _request_stream(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        json_body: Any | None = None,
        options: RequestOptions | None = None,
        operation: str | None = None,
        path_args: Mapping[str, str] | None = None,
    ) -> AsyncTermixStreamResponse:
        service = self.service
        if operation is not None:
            call = resolve_call(
                operation, await self._requestor.server_version(), path_args or {}, query, json_body
            )
            method, path, query, json_body = call.http_method, call.path, call.query, call.json_body
            if call.moved:
                service = MOVED_SERVICE
        return await self._requestor.request_stream(
            method,
            path,
            service=service,
            query=query,
            json_body=json_body,
            options=options,
        )

    async def _request_sse(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        json_body: Any | None = None,
        options: RequestOptions | None = None,
        operation: str | None = None,
        path_args: Mapping[str, str] | None = None,
    ) -> AsyncIterator[SSEEvent]:
        service = self.service
        if operation is not None:
            call = resolve_call(
                operation, await self._requestor.server_version(), path_args or {}, query, json_body
            )
            method, path, query, json_body = call.http_method, call.path, call.query, call.json_body
            if call.moved:
                service = MOVED_SERVICE
        return await self._requestor.request_sse(
            method,
            path,
            service=service,
            query=query,
            json_body=json_body,
            options=options,
        )
