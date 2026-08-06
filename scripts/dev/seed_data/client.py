"""A small HTTP client for the development data seeder.

Deliberately depends on nothing from ``galaxy.*`` so the seeder keeps working
against an instance running different code than the checkout it lives in.
"""

import logging
import time
from collections.abc import Iterable
from typing import (
    Any,
)
from urllib.parse import urljoin

import requests

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 60
JOB_POLL_INTERVAL = 1.0
TERMINAL_JOB_STATES = frozenset(["ok", "error", "deleted", "paused"])


class ApiError(RuntimeError):
    """A Galaxy API call returned an unexpected status code."""

    def __init__(self, method: str, url: str, status_code: int, body: str) -> None:
        self.status_code = status_code
        self.body = body
        super().__init__(f"{method} {url} -> {status_code}: {body[:500]}")


class JobTimeout(RuntimeError):
    """A job did not reach a terminal state in time."""


class GalaxyApiClient:
    """Thin wrapper over ``requests`` that speaks the Galaxy API.

    An instance is bound to a single API key. Use :meth:`as_user` to get a
    sibling client bound to a different key while sharing the same connection
    pool.
    """

    def __init__(
        self,
        url: str,
        api_key: str | None,
        timeout: int = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
    ) -> None:
        self.url = url.rstrip("/") + "/"
        self.api_key = api_key
        self.timeout = timeout
        self.session = session or requests.Session()

    def as_user(self, api_key: str) -> "GalaxyApiClient":
        return GalaxyApiClient(self.url, api_key, timeout=self.timeout, session=self.session)

    def _api_url(self, path: str) -> str:
        return urljoin(self.url, "api/" + path.lstrip("/"))

    def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        data: Any = None,
        allow_status: Iterable[int] = (),
    ) -> requests.Response:
        url = self._api_url(path)
        headers = {}
        if self.api_key:
            headers["x-api-key"] = self.api_key
        response = self.session.request(
            method,
            url,
            params=params,
            json=json_body,
            data=data,
            headers=headers,
            timeout=self.timeout,
        )
        if response.status_code >= 400 and response.status_code not in tuple(allow_status):
            raise ApiError(method, url, response.status_code, response.text)
        return response

    def get(self, path: str, **kwds: Any) -> Any:
        return self.request("GET", path, **kwds).json()

    def post(self, path: str, json_body: Any = None, **kwds: Any) -> Any:
        return self.request("POST", path, json_body=json_body, **kwds).json()

    def put(self, path: str, json_body: Any = None, **kwds: Any) -> Any:
        response = self.request("PUT", path, json_body=json_body, **kwds)
        return response.json() if response.content else None

    def delete(self, path: str, **kwds: Any) -> requests.Response:
        return self.request("DELETE", path, **kwds)

    def exists(self, path: str) -> bool:
        """True when ``path`` resolves to something other than a 404.

        Used to feature-detect endpoints that only exist on some branches.
        """
        response = self.request("GET", path, allow_status=range(400, 600))
        return response.status_code != 404

    def wait_for_job(self, job_id: str, timeout: int = 120) -> str:
        """Poll a job until it reaches a terminal state and return that state."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = self.get(f"jobs/{job_id}").get("state")
            if state in TERMINAL_JOB_STATES:
                return state
            time.sleep(JOB_POLL_INTERVAL)
        raise JobTimeout(f"Job {job_id} still not terminal after {timeout}s")
