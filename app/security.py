"""Security utilities: genuine cryptographic OTP, rate limiting, and session tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from threading import Lock


def normalize_phone_number(country_code: str, phone_number: str) -> str:
    """Normalize and validate an E.164 phone number (with strict +91 check)."""
    cc = re.sub(r"[^\d+]", "", country_code.strip())
    if not cc.startswith("+"):
        cc = f"+{cc}"
    if not re.fullmatch(r"\+\d{1,4}", cc):
        raise ValueError("Invalid country code.")

    digits = re.sub(r"\D", "", phone_number)
    if cc == "+91":
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if not re.fullmatch(r"[6-9]\d{9}", digits):
            raise ValueError("Please enter a valid 10-digit Indian mobile number.")
    else:
        if not re.fullmatch(r"\d{7,14}", digits):
            raise ValueError("Please enter a valid mobile number (7-14 digits).")

    return f"{cc}{digits}"


def generate_otp(length: int = 6) -> str:
    """Generate a cryptographically random numeric OTP."""
    upper = 10**length
    return f"{secrets.randbelow(upper):0{length}d}"


def hash_otp(phone: str, otp: str, salt: str, secret: str) -> str:
    """Hash an OTP using HMAC-SHA256 keyed with the server secret."""
    payload = f"{phone}:{otp}:{salt}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def verify_otp_hash(phone: str, otp: str, salt: str, expected_hash: str, secret: str) -> bool:
    computed = hash_otp(phone, otp, salt, secret)
    return hmac.compare_digest(computed, expected_hash)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_session_token(
    user_id: str,
    phone_number: str,
    secret: str,
    ttl_seconds: int = 60 * 60 * 24 * 14,
) -> str:
    """Create a signed stateless session token with expiry and unique token ID."""
    now = int(time.time())
    payload = {
        "uid": user_id,
        "phone": phone_number,
        "iat": now,
        "exp": now + ttl_seconds,
        "jti": secrets.token_urlsafe(12),
    }
    encoded_payload = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(
        secret.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded_payload}.{_b64url_encode(signature)}"


@dataclass(frozen=True)
class SessionClaims:
    user_id: str
    phone_number: str
    issued_at: int
    expires_at: int
    jti: str


def verify_session_token(token: str, secret: str) -> SessionClaims | None:
    """Verify HMAC signature and expiration of a session token."""
    try:
        parts = token.strip().split(".")
        if len(parts) != 2:
            return None
        encoded_payload, encoded_sig = parts
        expected_sig = hmac.new(
            secret.encode("utf-8"),
            encoded_payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
        provided_sig = _b64url_decode(encoded_sig)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
        now = int(time.time())
        if int(payload.get("exp", 0)) <= now:
            return None
        uid = str(payload.get("uid", "")).strip()
        phone = str(payload.get("phone", "")).strip()
        jti = str(payload.get("jti", "")).strip()
        if not uid or not phone or not jti:
            return None
        return SessionClaims(
            user_id=uid,
            phone_number=phone,
            issued_at=int(payload["iat"]),
            expires_at=int(payload["exp"]),
            jti=jti,
        )
    except Exception:
        return None


class SlidingWindowRateLimiter:
    """Thread-safe sliding window rate limiter for OTP and AI endpoints."""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_and_record(self, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.time()
        cutoff = now - window_seconds
        with self._lock:
            q = self._events[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
