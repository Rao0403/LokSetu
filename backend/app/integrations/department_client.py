from __future__ import annotations

import httpx
from fastapi import HTTPException


class SandboxUnavailable(Exception):
    pass


class DepartmentClient:
    def __init__(self, port, token, client=None):
        self.http = client or httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=3)
        self.headers = {"Authorization": f"Bearer {token}"}

    def request(self, method, path, *, missing=False, **kwargs):
        try:
            response = self.http.request(method, path, headers=self.headers, **kwargs)
            if missing and response.status_code == 404:
                return None
            if response.status_code in {404, 409, 422}:
                detail = response.json().get("detail")
                raise HTTPException(response.status_code, detail if isinstance(detail, str) else "The sandbox rejected this packet.")
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SandboxUnavailable("The local department sandbox is unavailable.") from exc
