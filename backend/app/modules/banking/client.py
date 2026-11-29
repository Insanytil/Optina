"""Thin client for the Enable Banking API (https://enablebanking.com/docs/api/reference/)."""

import time
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
import jwt

from app.core.config import API_DIR, settings


# Real banks return ~50 entries per page; years of history need hundreds of pages.
MAX_PAGES = 1000


class BankApiError(Exception):
    """The bank aggregator refused or failed a call."""

    def __init__(self, status: int, message: str, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code

    @property
    def rate_limited(self) -> bool:
        """The bank caps how often an account may be read (PSD2: ~4 times a day unattended)."""
        return self.status == 429 or self.code == "ASPSP_RATE_LIMIT_EXCEEDED"


@lru_cache
def _private_key() -> str:
    path = Path(settings.enable_banking_key_path)
    if not path.is_absolute():
        path = API_DIR / path
    return path.read_text(encoding="utf-8")


def _token() -> str:
    """Short-lived JWT signed with the application's private key."""
    if not settings.enable_banking_app_id:
        raise BankApiError(503, "La connexion bancaire n'est pas configurée sur le serveur.")
    now = int(time.time())
    return jwt.encode(
        {"iss": "enablebanking.com", "aud": "api.enablebanking.com", "iat": now, "exp": now + 3600},
        _private_key(),
        algorithm="RS256",
        headers={"kid": settings.enable_banking_app_id},
    )


class EnableBankingClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport

    async def _call(self, method: str, path: str, **kwargs) -> Any:
        async with httpx.AsyncClient(base_url=settings.enable_banking_api_url, timeout=30,
                                     transport=self.transport) as client:
            try:
                headers = {"Authorization": f"Bearer {_token()}", **(kwargs.pop("headers", None) or {})}
                response = await client.request(method, path, headers=headers, **kwargs)
            except httpx.HTTPError as error:
                cause = f" ({type(error).__name__}: {error})" if settings.environment == "development" else ""
                raise BankApiError(502, f"Le service bancaire ne répond pas. Réessayez dans un instant.{cause}") from None
        if response.status_code >= 400:
            code = None
            try:
                body = response.json()
                detail = body.get("message") or response.text
                code = body.get("error") if isinstance(body.get("error"), str) else None
            except (ValueError, AttributeError):
                detail = response.text
            raise BankApiError(response.status_code, str(detail)[:300], code)
        return response.json() if response.content else None

    async def aspsps(self, country: str) -> list[dict]:
        return (await self._call("GET", "/aspsps", params={"country": country}))["aspsps"]

    async def start_authorization(self, *, name: str, country: str, state: str, redirect_url: str,
                                  valid_until: datetime) -> str:
        """Returns the bank URL where the user gives consent."""
        body = {
            "access": {"valid_until": valid_until.isoformat()},
            "aspsp": {"name": name, "country": country},
            "state": state,
            "redirect_url": redirect_url,
            "psu_type": "personal",
        }
        return (await self._call("POST", "/auth", json=body))["url"]

    async def create_session(self, code: str) -> dict:
        return await self._call("POST", "/sessions", json={"code": code})

    async def delete_session(self, session_id: str) -> None:
        await self._call("DELETE", f"/sessions/{session_id}")

    async def balances(self, account_uid: str, psu: dict[str, str] | None = None) -> list[dict]:
        return (await self._call("GET", f"/accounts/{account_uid}/balances", headers=psu))["balances"]

    async def transactions(self, account_uid: str, date_from: date,
                           psu: dict[str, str] | None = None) -> list[dict]:
        """Every transaction since `date_from`, following continuation keys."""
        items: list[dict] = []
        params: dict[str, str] = {"date_from": date_from.isoformat()}
        for _ in range(MAX_PAGES):
            page = await self._call("GET", f"/accounts/{account_uid}/transactions", params=params, headers=psu)
            items.extend(page.get("transactions") or [])
            key = page.get("continuation_key")
            if not key:
                break
            params = {"date_from": date_from.isoformat(), "continuation_key": key}
        return items
