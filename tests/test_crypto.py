"""Column encryption compatibility tests."""

import pytest

from genro_toolbox.crypto import Encryptor


class TestEncryptorModeR:
    """Mode R (Reversible): Fernet, non-deterministic."""

    def setup_method(self):
        self.enc = Encryptor("test_secret_key_747")

    def test_encrypt_returns_prefixed_string(self):
        result = self.enc.encrypt("hello", "R")
        assert result.startswith("$R$")

    def test_decrypt_roundtrip(self):
        encrypted = self.enc.encrypt("my_api_token", "R")
        assert self.enc.decrypt(encrypted) == "my_api_token"

    def test_non_deterministic(self):
        e1 = self.enc.encrypt("same_value", "R")
        e2 = self.enc.encrypt("same_value", "R")
        assert e1 != e2

    def test_decrypt_different_values(self):
        e1 = self.enc.encrypt("value_a", "R")
        e2 = self.enc.encrypt("value_b", "R")
        assert self.enc.decrypt(e1) == "value_a"
        assert self.enc.decrypt(e2) == "value_b"

    def test_encrypt_none_returns_none(self):
        assert self.enc.encrypt(None, "R") is None

    def test_decrypt_none_returns_none(self):
        assert self.enc.decrypt(None) is None

    def test_unicode_roundtrip(self):
        text = "àèìòù €£¥ 日本語"
        encrypted = self.enc.encrypt(text, "R")
        assert self.enc.decrypt(encrypted) == text


class TestEncryptorModeQ:
    """Mode Q (Querable): AES-SIV, deterministic."""

    def setup_method(self):
        self.enc = Encryptor("test_secret_key_747")

    def test_encrypt_returns_prefixed_string(self):
        result = self.enc.encrypt("PRCGNN51P14F205K", "Q")
        assert result.startswith("$Q$")

    def test_decrypt_roundtrip(self):
        encrypted = self.enc.encrypt("PRCGNN51P14F205K", "Q")
        assert self.enc.decrypt(encrypted) == "PRCGNN51P14F205K"

    def test_deterministic(self):
        e1 = self.enc.encrypt("PRCGNN51P14F205K", "Q")
        e2 = self.enc.encrypt("PRCGNN51P14F205K", "Q")
        assert e1 == e2

    def test_different_values_different_ciphertext(self):
        e1 = self.enc.encrypt("AAAA", "Q")
        e2 = self.enc.encrypt("BBBB", "Q")
        assert e1 != e2

    def test_different_keys_different_ciphertext(self):
        enc2 = Encryptor("different_key")
        e1 = self.enc.encrypt("same", "Q")
        e2 = enc2.encrypt("same", "Q")
        assert e1 != e2


class TestEncryptorModeX:
    """Mode X (one-shot): SHA-256, irreversible."""

    def setup_method(self):
        self.enc = Encryptor("test_secret_key_747")

    def test_encrypt_returns_prefixed_string(self):
        result = self.enc.encrypt("auth_token_abc", "X")
        assert result.startswith("$X$")

    def test_decrypt_returns_none(self):
        encrypted = self.enc.encrypt("auth_token_abc", "X")
        assert self.enc.decrypt(encrypted) is None

    def test_verify_correct(self):
        encrypted = self.enc.encrypt("my_token", "X")
        assert self.enc.verify("my_token", encrypted) is True

    def test_verify_wrong(self):
        encrypted = self.enc.encrypt("my_token", "X")
        assert self.enc.verify("wrong_token", encrypted) is False

    def test_verify_empty_stored(self):
        assert self.enc.verify("value", None) is False
        assert self.enc.verify("value", "") is False

    def test_verify_non_x_prefix(self):
        assert self.enc.verify("value", "$R$something") is False

    def test_different_salts(self):
        e1 = self.enc.encrypt("same_token", "X")
        e2 = self.enc.encrypt("same_token", "X")
        assert e1 != e2
        assert self.enc.verify("same_token", e1) is True
        assert self.enc.verify("same_token", e2) is True


class TestEncryptorPlainFallback:
    """Plain text values without prefix are returned as-is."""

    def setup_method(self):
        self.enc = Encryptor("test_secret_key_747")

    def test_plain_string(self):
        assert self.enc.decrypt("plain_value") == "plain_value"

    def test_non_string(self):
        assert self.enc.decrypt(42) == 42

    def test_unknown_mode_raises(self):
        with pytest.raises(ValueError):
            self.enc.encrypt("value", "Z")


class TestEncryptorDecryptRow:
    """decrypt_row modifies a dict in place."""

    def setup_method(self):
        self.enc = Encryptor("test_secret_key_747")

    def test_dict_row(self):
        row = {
            "name": "Mario",
            "tax_id": self.enc.encrypt("PRCGNN51P14F205K", "Q"),
            "api_key": self.enc.encrypt("sk-12345", "R"),
        }
        self.enc.decrypt_row(row, {"tax_id": "Q", "api_key": "R"})
        assert row["name"] == "Mario"
        assert row["tax_id"] == "PRCGNN51P14F205K"
        assert row["api_key"] == "sk-12345"

    @pytest.mark.parametrize("stored_mode", [None, "R", "Q", "X"])
    def test_x_column_masks_any_stored_token(self, stored_mode):
        value = self.enc.encrypt("token", stored_mode) if stored_mode else "token"
        row = {"token": value, "legacy": "plain"}
        self.enc.decrypt_row(row, {"token": "X", "legacy": "R"})
        assert row == {"token": None, "legacy": "plain"}

    def test_x_column_skips_decryption_and_preserves_partial_rows(self):
        row = {"token": self.enc.encrypt("token", "R"), "empty": None}
        Encryptor().decrypt_row(row, {"token": "X", "empty": "X", "missing": "X"})
        assert row == {"token": None, "empty": None}

    def test_none_values_skipped(self):
        row = {"tax_id": None}
        self.enc.decrypt_row(row, {"tax_id": "Q"})
        assert row["tax_id"] is None

    def test_empty_encrypted_columns(self):
        row = {"name": "Mario"}
        self.enc.decrypt_row(row, {})
        assert row["name"] == "Mario"

    def test_missing_field_skipped(self):
        row = {"name": "Mario"}
        self.enc.decrypt_row(row, {"tax_id": "Q"})
        assert "tax_id" not in row


def test_key_and_invalid_hash():
    with pytest.raises(ValueError, match="No encryption key"):
        Encryptor().encrypt("text")
    for value in ("$X$zz$bad", "$X$00$bad", "$X$" + "00" * 16 + "$é"):
        assert not Encryptor().verify("text", value)


def test_original_genropy_vectors():
    enc = Encryptor("fixture-key")
    reversible = "$R$gAAAAABrIvTPNAttj045f9UBhOraCFa7k6-BRjne9YeqGgNPMgjKzCzlfSGgAxW3tYNqWUi8Ztm10hsMBOOKwJimlDFcFXBQow=="
    searchable = "$Q$cK4lRqGshiebC5EhxKne3bgEWq7fa8dh"
    token_hash = (
        "$X$536bdcda5355a3a27e5ddbb6a600a048$"
        "adf788a2f83e87413db197b6d3753a1304cf1a212302f812d6cf102dc0577f31"
    )
    assert enc.decrypt(reversible) == enc.decrypt(searchable) == "Èsempio"
    assert enc.encrypt("Èsempio", "Q") == searchable
    assert enc.verify("Èsempio", token_hash)


def test_key_presence_and_incomplete_hash():
    assert not Encryptor().has_key
    assert Encryptor("fixture-key").has_key
    assert not Encryptor().verify("token", "$X$missing-separator")
