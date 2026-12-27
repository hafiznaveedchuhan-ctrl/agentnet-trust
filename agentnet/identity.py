"""Identity: every agent and owner is an Ed25519 key pair.

The agent id is derived from the public key, so an id cannot be claimed
without the matching private key. Every message an agent sends is signed.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives import serialization


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def canonical(obj) -> bytes:
    """Stable JSON bytes so both sides sign/verify exactly the same thing."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def id_from_pubkey(pub: bytes, prefix: str) -> str:
    return f"{prefix}_{hashlib.sha256(pub).hexdigest()[:16]}"


@dataclass
class KeyPair:
    private: Ed25519PrivateKey
    prefix: str = "agt"

    @classmethod
    def generate(cls, prefix: str = "agt") -> "KeyPair":
        return cls(Ed25519PrivateKey.generate(), prefix)

    @property
    def public_bytes(self) -> bytes:
        return self.private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )

    @property
    def public_b64(self) -> str:
        return b64(self.public_bytes)

    @property
    def id(self) -> str:
        return id_from_pubkey(self.public_bytes, self.prefix)

    def sign(self, data: bytes) -> str:
        return b64(self.private.sign(data))


def verify(pub_b64: str, data: bytes, sig_b64: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(unb64(pub_b64)).verify(unb64(sig_b64), data)
        return True
    except (InvalidSignature, ValueError):
        return False


@dataclass
class Envelope:
    """A signed message. `sender` is a claim; the signature proves it."""

    sender: str
    kind: str
    body: dict
    nonce: str = field(default_factory=lambda: b64(os.urandom(12)))
    ts: float = field(default_factory=time.time)
    sig: str = ""

    def payload(self) -> bytes:
        return canonical(
            {"sender": self.sender, "kind": self.kind, "body": self.body,
             "nonce": self.nonce, "ts": round(self.ts, 3)}
        )

    def signed_by(self, keys: KeyPair) -> "Envelope":
        self.sig = keys.sign(self.payload())
        return self
