"""Small client for the Schiphol Public Flight API (OAuth2 client credentials)."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime

import aiohttp

from .const import API_URL, MAX_PAGES, PAGE_SIZE


class AuthError(Exception):
    """Credentials rejected."""


class ApiError(Exception):
    """Other API problem."""


class ForbiddenError(AuthError):
    """Token OK, but the API refuses it (subscription not approved / wrong audience)."""


class SchipholClient:
    def __init__(self, session: aiohttp.ClientSession, client_id: str, client_secret: str,
                 token_url: str, audience: str | None = None) -> None:
        self._session = session
        self._client_id = client_id
        self._client_secret = client_secret
        self._token_url = token_url
        self._audience = audience or None
        self._token: str | None = None
        self._exp = 0.0
        self._lock = asyncio.Lock()

    async def _get_token(self) -> str:
        async with self._lock:
            if self._token and time.monotonic() < self._exp:
                return self._token
            data = {
                "grant_type": "client_credentials",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            }
            if self._audience:
                data["audience"] = self._audience
            try:
                async with self._session.post(
                    self._token_url, data=data, timeout=aiohttp.ClientTimeout(total=20)
                ) as r:
                    body = await r.text()
                    if r.status in (400, 401, 403):
                        raise AuthError(f"Token request rejected ({r.status}): {body[:200]}")
                    if r.status >= 400:
                        raise ApiError(f"Token endpoint HTTP {r.status}: {body[:200]}")
                    j = await r.json(content_type=None)
            except aiohttp.ClientError as err:
                raise ApiError(f"Cannot reach token endpoint: {err}") from err
            if "access_token" not in j:
                raise AuthError("Token response has no access_token")
            self._token = j["access_token"]
            self._exp = time.monotonic() + int(j.get("expires_in", 1800)) - 60
            return self._token

    async def arrivals(self, start: datetime, end: datetime, max_pages: int = MAX_PAGES) -> list[dict]:
        """All arrivals with scheduleDateTime in [start, end] (local AMS time)."""
        params = {
            "flightDirection": "A",
            "fromDateTime": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "toDateTime": end.strftime("%Y-%m-%dT%H:%M:%S"),
            "searchDateTimeField": "scheduleDateTime",
            "sort": "+scheduleDateTime",
        }
        flights: list[dict] = []
        for page in range(max_pages):
            headers = {"Authorization": f"Bearer {await self._get_token()}",
                       "Accept": "application/json"}
            params["page"] = page
            try:
                async with self._session.get(
                    API_URL, headers=headers, params=params,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as r:
                    if r.status in (204, 404):
                        break
                    if r.status in (401, 403):
                        self._token = None
                        raise ForbiddenError(
                            f"API rejected token ({r.status}): {(await r.text())[:300]}")
                    if r.status == 429:
                        raise ApiError(f"Rate limited (Retry-After={r.headers.get('Retry-After')})")
                    if r.status >= 400:
                        raise ApiError(f"HTTP {r.status} on page {page}: {(await r.text())[:300]}")
                    batch = (await r.json(content_type=None) or {}).get("flights", []) or []
            except aiohttp.ClientError as err:
                raise ApiError(f"Connection error: {err}") from err
            flights.extend(batch)
            if len(batch) < PAGE_SIZE:
                break
        return flights
