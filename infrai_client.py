"""Small Infrai REST client shared by the API route and queue worker."""

from __future__ import annotations

import hashlib
import json
import os
import time
from types import SimpleNamespace
from typing import Any, Callable

import httpx


class InfraiError(Exception):
    def __init__(self, code: str, detail: dict[str, Any], status_code: int) -> None:
        super().__init__(detail.get("message") or code)
        self.code = code
        self.detail = detail
        self.status_code = status_code


class InfraiClient:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str = "https://api.infrai.cc",
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        key = api_key or os.environ["INFRAI_API_KEY"]
        self._http = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {key}"},
            timeout=20.0,
            transport=transport,
        )
        self._sleep = sleep
        # These names keep application call sites close to the public capability map.
        self.errors = SimpleNamespace(capture=self._capture_error)
        self.queue = SimpleNamespace(consume=self._consume_queue)

    def close(self) -> None:
        self._http.close()

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> dict[str, Any]:
        for attempt in range(4):
            response = self._http.request(
                method=method,
                url=path,
                json=payload,
                headers={"Idempotency-Key": idempotency_key},
            )
            try:
                envelope = response.json()
            except ValueError:
                response.raise_for_status()
                raise RuntimeError("Infrai returned a non-JSON response")

            if response.status_code == 429 and attempt < 3:
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else 2**attempt
                self._sleep(delay)
                continue

            if not envelope.get("ok"):
                detail = envelope.get("error") or {}
                raise InfraiError(
                    str(detail.get("code", "INFRAI_REQUEST_REJECTED")),
                    detail,
                    response.status_code,
                )
            response.raise_for_status()
            return envelope.get("data") or {}

        raise RuntimeError("Retry budget exhausted")

    def _capture_error(self, **exception_payload: Any) -> dict[str, Any]:
        serialized = json.dumps(exception_payload, sort_keys=True, separators=(",", ":"))
        key = "error:" + hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        return self._request(
            "POST", "/v1/errors/capture", exception_payload, idempotency_key=key
        )

    def _consume_queue(
        self, *, queue: str, max_messages: int, visibility_timeout: int
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/v1/queue/consume",
            {
                "queue": queue,
                "max_messages": max_messages,
                "visibility_timeout": visibility_timeout,
            },
            idempotency_key=f"consume:{queue}:{max_messages}:{visibility_timeout}",
        )
