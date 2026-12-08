// Copyright 2026 Softwell S.r.l. - Genro Team
// SPDX-License-Identifier: Apache-2.0
import {fromParts} from '../src/uid.js';

// Python get_uuid() vectors from rs/src/uid.rs, followed by both sides of 62**12.
const vectors = [
    [1735689600, '000000000000000000', 'Z000000000000000000000'],
    [1735689599.999999, 'ffffffffffffffffff', 'ZzzzzzzzzzSkYaaiXSSTS3'],
    [1795942332.123456, '000102030405060708', 'Z0H6mYNdPk005McJmDgrvc'],
    [1735689600.000062, 'aee5720ee830681000', 'Z000000010000000000000'],
    [1735689600, 'aee5720ee830680fff', 'Z000000000zzzzzzzzzzzz'],
    [1735689600, 'aee5720ee830681001', 'Z000000000000000000001'],
];

export function checkVectors() {
    for (const [seconds, hex, expected] of vectors) {
        const bytes = Uint8Array.from(hex.match(/../g), pair => parseInt(pair, 16));
        const actual = fromParts(BigInt(Math.trunc(seconds * 1e6)), bytes);
        if (actual !== expected) throw new Error(`${hex}: expected ${expected}, got ${actual}`);
    }
}

export function checkGenerator(getUuid) {
    const ids = new Set();
    for (let i = 0; i < 1000; i++) {
        const id = getUuid();
        if (typeof id !== 'string' || id.length !== 22 || !/^Z[0-9A-Za-z]{21}$/.test(id)) {
            throw new Error(`Invalid ID: ${id}`);
        }
        ids.add(id);
    }
    if (ids.size !== 1000) throw new Error('Duplicate ID');

    const now = Date.now;
    const cryptoDescriptor = Object.getOwnPropertyDescriptor(globalThis, 'crypto');
    try {
        Date.now = () => 1735689600001;
        const crypto = {
            getRandomValues(bytes) {
                if (!(bytes instanceof Uint8Array) || bytes.length !== 9) throw new Error('Expected nine bytes');
                return bytes.fill(255);
            },
        };
        Object.defineProperty(globalThis, 'crypto', {value: crypto, configurable: true});
        if (getUuid() !== 'Z0000000G8SkYaaiXSSTS3') throw new Error('Clock or random byte mismatch');
        Object.defineProperty(globalThis, 'crypto', {value: undefined});
        try {
            getUuid();
        } catch (error) {
            if (error instanceof TypeError) return;
            throw error;
        }
        throw new Error('Generated an ID without Web Crypto');
    } finally {
        Date.now = now;
        if (cryptoDescriptor) Object.defineProperty(globalThis, 'crypto', cryptoDescriptor);
        else delete globalThis.crypto;
    }
}
