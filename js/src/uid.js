// Copyright 2026 Softwell S.r.l. - Genro Team
// SPDX-License-Identifier: Apache-2.0

const alphabet = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz';
const epochUs = 1735689600000000n; // 2025-01-01 UTC

function base62(value, width) {
    let result = '';
    for (let i = 0; i < width; i++) {
        // Python's remainder is nonnegative even before the epoch.
        const digit = (value % 62n + 62n) % 62n;
        result = alphabet[Number(digit)] + result;
        value = (value - digit) / 62n;
    }
    return result;
}

// Fixed widths discard high digits, including random overflow.
export function fromParts(unixUs, bytes) {
    let random = 0n;
    for (const byte of bytes) random = (random << 8n) | BigInt(byte);
    return 'Z' + base62(unixUs - epochUs, 9) + base62(random, 12);
}

export function getUuid() {
    const unixUs = BigInt(Date.now()) * 1000n;
    const bytes = globalThis.crypto.getRandomValues(new Uint8Array(9));
    return fromParts(unixUs, bytes);
}
