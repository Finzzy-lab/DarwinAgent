"""Cryptographic section authorization tickets for Darwin.

Tickets are short-lived capabilities signed with a user-provided secret. The
LLM never receives the secret and cannot mint or broaden a ticket.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time


class AuthorizationError(ValueError):
    pass


class SectionAuthorizer:
    def __init__(self, secret: str | bytes) -> None:
        value = secret.encode("utf-8") if isinstance(secret, str) else secret
        if len(value) < 16:
            raise AuthorizationError("Yetkilendirme sırrı en az 16 byte olmalı.")
        self._secret = value

    @staticmethod
    def _encode(value: str) -> str:
        return base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii").rstrip("=")

    @staticmethod
    def _decode(value: str) -> str:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode("utf-8")

    def issue(self, session_id: str, scopes: tuple[str, ...], ttl_seconds: int = 3600, now: int | None = None) -> str:
        if not session_id or not scopes:
            raise AuthorizationError("Bilet için oturum ve en az bir kapsam gerekli.")
        ttl_seconds = max(1, min(int(ttl_seconds), 86_400))
        issued = int(time.time() if now is None else now)
        nonce = secrets.token_urlsafe(12)
        payload = f"v1|{session_id}|{','.join(sorted(set(scopes)))}|{issued + ttl_seconds}|{nonce}"
        signature = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{self._encode(payload)}.{signature}"

    def verify(self, ticket: str, session_id: str, scope: str, now: int | None = None) -> bool:
        try:
            encoded, signature = ticket.split(".", 1)
            payload = self._decode(encoded)
            version, ticket_session, scope_text, expires, _nonce = payload.split("|", 4)
            if version != "v1" or ticket_session != session_id or scope not in scope_text.split(","):
                return False
            expected = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                return False
            return int(now if now is not None else time.time()) <= int(expires)
        except (ValueError, TypeError, UnicodeDecodeError, base64.binascii.Error):
            return False
