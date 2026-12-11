from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import secrets
import socket
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import bcrypt
import jwt

from app.core.config import get_settings


SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def hash_password(password: str) -> str:
    pw_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(pw_bytes, salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_session_token(user_id: int, username: str, role: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.SESSION_EXPIRE_HOURS)).timestamp()),
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def decode_session_token(token: str) -> Optional[Dict[str, Any]]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def create_csrf_token(session_jti: str = "") -> str:
    settings = get_settings()
    nonce = secrets.token_urlsafe(24)
    msg = f"{nonce}:{session_jti}".encode("utf-8")
    sig = hmac.new(settings.CSRF_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"{nonce}.{sig}"


def verify_csrf_token(cookie_token: str, header_token: str, session_jti: str = "") -> bool:
    if not cookie_token or not header_token:
        return False
    if not hmac.compare_digest(cookie_token, header_token):
        return False
    parts = cookie_token.split(".", 1)
    if len(parts) != 2:
        return False
    nonce, sig = parts
    settings = get_settings()
    expected = hmac.new(
        settings.CSRF_SECRET.encode("utf-8"),
        f"{nonce}:{session_jti}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(sig, expected)


def create_signed_download_token(resource_type: str, resource_id: int, ttl_seconds: int = 3600) -> tuple[str, int]:
    settings = get_settings()
    exp = int(time.time()) + ttl_seconds
    msg = f"{resource_type}:{resource_id}:{exp}".encode("utf-8")
    sig = hmac.new(settings.SIGNED_URL_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return sig, exp


def verify_signed_download_token(resource_type: str, resource_id: int, token: str, exp: int) -> bool:
    if not token or exp < int(time.time()):
        return False
    settings = get_settings()
    msg = f"{resource_type}:{resource_id}:{exp}".encode("utf-8")
    expected = hmac.new(settings.SIGNED_URL_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(token, expected)


def sanitize_filename(filename: str, fallback: str = "file") -> str:
    base = Path(filename).name.strip()
    cleaned = SAFE_FILENAME_RE.sub("_", base).strip("._")
    return cleaned[:160] if cleaned else fallback


def is_safe_public_url(url: str) -> tuple[bool, str]:
    """Validate URL to mitigate SSRF attacks: only HTTPS/HTTP to public non-private IPs."""
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False, "Malformed URL"

    if parsed.scheme not in ("http", "https"):
        return False, "Only HTTP and HTTPS URLs are allowed"
    if not parsed.hostname:
        return False, "Missing hostname"
    if parsed.username or parsed.password:
        return False, "Embedded credentials in URLs are forbidden"

    hostname = parsed.hostname.lower()
    if hostname in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "169.254.169.254"):
        return False, "Access to local or metadata hosts is forbidden"

    try:
        ip_obj = ipaddress.ip_address(hostname)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
        ):
            return False, "Private or reserved IP targets are forbidden"
    except ValueError:
        # Hostname is a domain name; resolve and verify none of its IPs are private
        try:
            infos = socket.getaddrinfo(hostname, None)
            for info in infos:
                addr = info[4][0]
                ip_obj = ipaddress.ip_address(addr)
                if (
                    ip_obj.is_private
                    or ip_obj.is_loopback
                    or ip_obj.is_link_local
                    or ip_obj.is_multicast
                    or ip_obj.is_reserved
                ):
                    return False, "URL resolves to a private or restricted IP address"
        except socket.gaierror:
            # DNS resolution might fail offline or for invalid domains
            return False, "Hostname could not be resolved"

    return True, "OK"


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding window rate limiter for login and sensitive endpoints."""

    def __init__(self) -> None:
        self._attempts: Dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_and_record(self, key: str, max_attempts: int, window_seconds: int) -> tuple[bool, int]:
        now = time.time()
        cutoff = now - window_seconds
        with self._lock:
            q = self._attempts[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= max_attempts:
                retry_after = max(1, int(q[0] + window_seconds - now))
                return False, retry_after
            q.append(now)
            return True, 0

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)


login_rate_limiter = SlidingWindowRateLimiter()
