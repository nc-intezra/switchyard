"""Encryption for secrets stored in the database (device credentials).

SWITCHYARD_CREDENTIAL_KEY holds one or more Fernet keys, comma-separated,
newest first. New values are encrypted with the first key; any listed key can
decrypt. To rotate: put a new key first, run
`python -m switchyard.cli rotate-credentials`, then drop the old key.
"""

from cryptography.fernet import Fernet, InvalidToken, MultiFernet


class SecretsUnavailable(Exception):
    """No credential key is configured, or it can't decrypt a stored value."""


def generate_key() -> str:
    return Fernet.generate_key().decode()


class SecretBox:
    def __init__(self, keys: str | None) -> None:
        parts = [k.strip() for k in (keys or "").split(",") if k.strip()]
        try:
            self._fernet = MultiFernet([Fernet(k) for k in parts]) if parts else None
        except ValueError as exc:
            raise SecretsUnavailable("SWITCHYARD_CREDENTIAL_KEY is not a valid Fernet key") from exc

    @property
    def available(self) -> bool:
        return self._fernet is not None

    def _require(self) -> MultiFernet:
        if self._fernet is None:
            raise SecretsUnavailable(
                "SWITCHYARD_CREDENTIAL_KEY is not set; device credentials can't be stored"
            )
        return self._fernet

    def encrypt(self, value: str) -> bytes:
        return self._require().encrypt(value.encode())

    def decrypt(self, token: bytes) -> str:
        try:
            return self._require().decrypt(token).decode()
        except InvalidToken as exc:
            raise SecretsUnavailable(
                "stored secret can't be decrypted with the current keys"
            ) from exc

    def rotate(self, token: bytes) -> bytes:
        """Re-encrypt with the newest key."""
        try:
            return self._require().rotate(token)
        except InvalidToken as exc:
            raise SecretsUnavailable(
                "stored secret can't be decrypted with the current keys"
            ) from exc
