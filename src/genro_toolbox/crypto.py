"""Genro-compatible column encryption. Install genro-toolbox[crypto]."""

import base64
import hashlib
import hmac
import os

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.ciphers.aead import AESSIV

SALT_LENGTH = 16
PREFIX_R = "$R$"
PREFIX_Q = "$Q$"
PREFIX_X = "$X$"


def _derive_fernet_key(secret_key):
    """Derive a 32-byte url-safe base64 Fernet key from an arbitrary secret."""
    dk = hashlib.sha256(secret_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(dk)


def _derive_siv_key(secret_key):
    """Derive a 64-byte key for AES-SIV (requires 256 or 512 bit key).

    AES-SIV with a 512-bit key uses AES-256 internally.
    """
    dk = hashlib.sha512(secret_key.encode("utf-8")).digest()
    return dk


class Encryptor:
    """Encrypt and decrypt values using one of three modes.

    Modes:

    - ``'R'`` (Reversible): Fernet (AES-128-CBC + HMAC-SHA256).
      Non-deterministic. Use for secrets (API tokens, service passwords).
    - ``'Q'`` (Queryable): AES-SIV deterministic encryption.
      Same plaintext + same key = same ciphertext. Use for searchable
      personal data (tax IDs, IBANs).
    - ``'X'`` (one-shot): SHA-256 hash with per-value random salt.
      Irreversible. Use for tokens you issue.

    Encrypted values are stored with a prefix: ``$R$``, ``$Q$``, ``$X$``.

    Encryption and R/Q decryption require a configured key. Verification
    of X hashes and reading legacy plaintext do not.

    Args:
        secret_key: The master secret key string, or ``None``.
    """

    def __init__(self, secret_key=None):
        self._secret_key = secret_key
        self._fernet = None
        self._siv_key = None

    def _ensure_key(self):
        if not self._secret_key:
            raise ValueError("No encryption key configured. Pass a secret key to Encryptor.")
        if self._fernet is None:
            self._siv_key = _derive_siv_key(self._secret_key)
            self._fernet = Fernet(_derive_fernet_key(self._secret_key))

    @property
    def has_key(self):
        """Return ``True`` if an encryption key is configured."""
        return bool(self._secret_key)

    def encrypt(self, value, mode="R"):
        """Encrypt a value according to the specified mode.

        Args:
            value: The plaintext string to encrypt.
            mode: One of ``'R'``, ``'Q'``, ``'X'``.

        Returns:
            The encrypted string with mode prefix.
        """
        if value is None:
            return None
        self._ensure_key()
        text = str(value).encode("utf-8")
        if mode == "R":
            return PREFIX_R + self._fernet.encrypt(text).decode("ascii")
        if mode == "Q":
            ct = AESSIV(self._siv_key).encrypt(text, None)
            return PREFIX_Q + base64.b64encode(ct).decode("ascii")
        if mode == "X":
            salt = os.urandom(SALT_LENGTH)
            h = hashlib.sha256(salt + text).hexdigest()
            return PREFIX_X + salt.hex() + "$" + h
        raise ValueError(f"Unknown encryption mode: {mode!r}")

    def decrypt(self, value):
        """Decrypt an encrypted value, detecting the mode from its prefix.

        For mode ``'X'``, returns ``None`` (irreversible).
        Values without a recognized prefix are returned as-is (migration fallback).
        """
        if value is None:
            return None
        if not isinstance(value, str):
            return value
        if value.startswith(PREFIX_X):
            return None
        if not (value.startswith(PREFIX_R) or value.startswith(PREFIX_Q)):
            return value
        self._ensure_key()
        if value.startswith(PREFIX_R):
            token = value[len(PREFIX_R) :].encode("ascii")
            return self._fernet.decrypt(token).decode("utf-8")
        ct = base64.b64decode(value[len(PREFIX_Q) :])
        return AESSIV(self._siv_key).decrypt(ct, None).decode("utf-8")

    def verify(self, plain_value, stored_hash):
        """Verify a plain value against a stored mode-X hash.

        Returns ``True`` if the plain value matches.
        Uses the salt embedded in the stored value.
        """
        if not stored_hash or not isinstance(stored_hash, str):
            return False
        if not stored_hash.startswith(PREFIX_X):
            return False
        parts = stored_hash[len(PREFIX_X) :].split("$", 1)
        if len(parts) != 2:
            return False
        try:
            salt = bytes.fromhex(parts[0])
        except ValueError:
            return False
        if len(salt) != SALT_LENGTH:
            return False
        expected_hash = parts[1]
        text = str(plain_value).encode("utf-8")
        actual_hash = hashlib.sha256(salt + text).hexdigest()
        return hmac.compare_digest(actual_hash.encode(), expected_hash.encode())

    def decrypt_row(self, row, encrypted_columns):
        """Decrypt all encrypted fields in a row dict, in place.

        Columns declared as X always read as None, even when legacy
        rows contain plaintext or reversible ciphertext.

        Args:
            row: A dict-like row object (modified in place).
            encrypted_columns: A dict ``{field_name: mode}`` from the
                compiled query's ``encryptedColumns``.
        """
        for field, mode in encrypted_columns.items():
            v = row.get(field)
            if v is not None:
                row[field] = None if mode == "X" else self.decrypt(v)
