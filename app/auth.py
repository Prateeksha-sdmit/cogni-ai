"""Password hashing and signed session cookies. No extra packages."""

import base64
import binascii
import hashlib
import hmac
import secrets
import time

from . import config

ITERATIONS = 120_000


def hash_password(password: str) -> str:
    """Return a salted PBKDF2 hash: pbkdf2_sha256$iterations$salt$hash."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    """True when the password matches the stored hash."""
    if not stored:
        return False
    try:
        algorithm, iterations, salt_hex, hash_hex = stored.split("$")
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    try:
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), hash_hex)


def secret_key() -> bytes:
    """Signing key from SECRET_KEY, or a random key saved in data/secret.key."""
    if config.SECRET_KEY:
        return config.SECRET_KEY.encode()
    path = config.DATA_DIR / "secret.key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(secrets.token_bytes(32))
    return path.read_bytes()


def _sign(body: str) -> str:
    return hmac.new(secret_key(), body.encode(), hashlib.sha256).hexdigest()[:32]


def create_token(user_id: int, days: int | None = None) -> str:
    """Make a signed token that holds the user id and the expiry time."""
    days = days if days is not None else config.SESSION_DAYS
    expires = int(time.time()) + days * 86400
    raw = f"{user_id}:{expires}".encode()
    body = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return f"{body}.{_sign(body)}"


def read_token(token: str | None) -> int | None:
    """Return the user id from a valid, unexpired token. Else None."""
    if not token or "." not in token:
        return None
    try:
        body, signature = token.split(".", 1)
        if not hmac.compare_digest(signature, _sign(body)):
            return None
        padded = body + "=" * (-len(body) % 4)
        user_id, expires = base64.urlsafe_b64decode(padded).decode().split(":")
        if int(expires) < time.time():
            return None
        return int(user_id)
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None
