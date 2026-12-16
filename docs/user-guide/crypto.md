# Genro column encryption

Install `genro-toolbox[crypto]`. Pass the same secret used by the original
GenroPy application when reading existing data. The caller owns key storage.

```python
import os
from genro_toolbox.crypto import Encryptor

enc = Encryptor(os.environ["GNR_ENCRYPTION_KEY"])
stored = enc.encrypt("customer reference", "Q")
assert enc.decrypt(stored) == "customer reference"
assert enc.encrypt("customer reference", "Q") == stored
```

| Mode | Stored format | Read behavior |
| --- | --- | --- |
| R | `$R$` and a randomized Fernet token | Original text |
| Q | `$Q$` and deterministic AES-SIV ciphertext | Original text. Equality searches reveal repeated values |
| X | `$X$` and a random salt plus SHA-256 digest | None. Use `enc.verify(candidate, stored_hash)` for high-entropy issued tokens |

Use X only for random tokens. Passwords require a dedicated password hash.
Values are converted to text before encryption. None stays None.
The prefix selects the decoder. For compatibility, unprefixed strings pass
through unchanged. This behavior does not migrate historical plaintext.
Keep the secret outside the model and avoid logging decrypted rows.
