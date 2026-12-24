"""Password hashing with scrypt, which is part of Python."""
import base64
import hashlib
import hmac
import os


N, R, P = 2 ** 15, 8, 3
MIN_LENGTH = 12


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=N, r=R, p=P,
        maxmem=64 * 1024 * 1024, dklen=32
    )


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    parts = (salt, _scrypt(password, salt))

    return "$".join(base64.b64encode(part).decode() for part in parts)


def password_matches(password: str, stored: str) -> bool:
    salt, expected = (base64.b64decode(part) for part in stored.split("$"))

    return hmac.compare_digest(_scrypt(password, salt), expected)


# Checked when the email is unknown, so both cases take the same time.
NOBODY = hash_password(os.urandom(16).hex())
