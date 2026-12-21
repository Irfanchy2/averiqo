"""Authenticated encryption for secrets at rest (broker bridge tokens, MFA seeds).

AES-256-GCM with a per-record random nonce. Every ciphertext is bound to an *associated data*
context (for example ``"broker_connection:<uuid>:bridge_token"``) so a ciphertext copied from one
row into another fails to decrypt. Key ids allow rotation: new data uses the first key,
old data stays readable with any configured key.
"""

from __future__ import annotations

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_VERSION = b"\x01"


class DecryptionError(Exception):
    pass


class CredentialCipher:
    def __init__(self, keys: list[tuple[str, bytes]]):
        if not keys:
            raise ValueError("at least one encryption key is required")
        for key_id, key in keys:
            if len(key) != 32:
                raise ValueError(f"key {key_id} must be 32 bytes")
            if not key_id.isascii() or len(key_id.encode()) > 32:
                raise ValueError("key ids must be ASCII and at most 32 bytes")
        self._primary_id, _ = keys[0]
        self._keys = {key_id: AESGCM(key) for key_id, key in keys}

    def encrypt(self, plaintext: str, context: str) -> bytes:
        nonce = os.urandom(12)
        kid = self._primary_id.encode()
        ciphertext = self._keys[self._primary_id].encrypt(nonce, plaintext.encode(), context.encode())
        return _VERSION + bytes([len(kid)]) + kid + nonce + ciphertext

    def decrypt(self, blob: bytes, context: str) -> str:
        try:
            if blob[:1] != _VERSION:
                raise DecryptionError("unknown ciphertext version")
            kid_len = blob[1]
            kid = blob[2 : 2 + kid_len].decode()
            nonce = blob[2 + kid_len : 14 + kid_len]
            ciphertext = blob[14 + kid_len :]
            aead = self._keys.get(kid)
            if aead is None:
                raise DecryptionError(f"no key configured for key id '{kid}'")
            return aead.decrypt(nonce, ciphertext, context.encode()).decode()
        except (InvalidTag, IndexError, UnicodeDecodeError) as exc:
            raise DecryptionError("ciphertext failed authentication") from exc

    def key_id_of(self, blob: bytes) -> str:
        return blob[2 : 2 + blob[1]].decode()


def generate_key_entry(key_id: str = "k1") -> str:
    import base64

    return f"{key_id}:{base64.b64encode(os.urandom(32)).decode()}"
