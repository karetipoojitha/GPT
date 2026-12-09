"""Password hashing and login tokens, using only Python's standard library.

Passwords: scrypt
  - A password is never stored. We store scrypt(password, salt): a slow, memory-hungry
    hash, so guessing millions of passwords from a stolen database is impractical.
  - Each password gets its own random salt, so two users with the same password get
    different hashes.
  - Checking uses hmac.compare_digest, which takes the same time whether the first or
    the last character differs (no timing hints).

Login tokens
  - After login the browser gets a random 256-bit token in an HttpOnly cookie
    (JavaScript can't read it, so a malicious script can't steal it).
  - The database stores only sha256(token). A token can't be rebuilt from its hash.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

# scrypt cost: n = CPU/memory cost (2^14 ≈ 16 MB of memory, ~50 ms), r = block size, p = parallelism.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
SALT_BYTES, KEY_BYTES = 16, 32


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    key = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=KEY_BYTES)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    """True if `password` matches the stored hash. Never raises on a malformed hash."""
    try:
        algorithm, n, r, p, salt, key = stored.split("$")
        if algorithm != "scrypt":
            return False
        expected = base64.b64decode(key)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=base64.b64decode(salt),
            n=int(n), r=int(r), p=int(p), dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# Checked when a username doesn't exist, so a wrong username takes as long as a wrong
# password: response time doesn't reveal which usernames exist.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
