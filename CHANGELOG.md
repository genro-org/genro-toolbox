# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.22.2] - 2026-12-29

### Fixed

- Preserve existing instance values and bound receivers across mixin overrides.
- Avoid duplicate top layers and visit shared dependencies at their first occurrence.
- Restore the active layer at each step of synchronous generator chains, including
  delayed iteration, exceptions and early close.

## [0.22.1] - 2026-12-17

### Fixed

- Python: mask columns declared as X in `Encryptor.decrypt_row()` even when
  stored values are plaintext or reversible ciphertext. Existing data is unchanged.

## [0.22.0] - 2026-12-16

### Added

- Add `genro_toolbox.crypto.Encryptor` for Genro-compatible R/Q/X columns via the `crypto` extra.
- Python method composition in `genro_toolbox.mixins`, with class and instance
  targets, cooperative overrides, ordered hooks and per-receiver call tracking.

## [0.21.0] - 2026-12-11

### Added

- JavaScript: `sign`, `verify`, `verifyBytes`, `SignatureError` and `SignatureExpired` in `@genrojs/toolbox`.
  The token format is the same as in Python: `<b64 payload>.<b64 expiry>.<b64 HMAC-SHA256>`.
  The functions are synchronous and run in the browser, Node, Bun and Workers.
- Python: `verify_bytes` returns the payload of a token as bytes.

### Changed

- Python: `sign` accepts `str` or `bytes` as payload.

[Unreleased]: https://github.com/genro-org/genro-toolbox/compare/v0.21.0...HEAD
[0.21.0]: https://github.com/genro-org/genro-toolbox/compare/v0.20.0...v0.21.0
