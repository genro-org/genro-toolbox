// Copyright 2026 Softwell S.r.l. - Genro Team
// SPDX-License-Identifier: Apache-2.0
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHmac, randomBytes} from 'node:crypto';
import {deflateSync} from 'node:zlib';
import {sign, verify, verifyBytes, SignatureError, SignatureExpired} from '@genrojs/toolbox';

// Tokens produced by genro_toolbox.signing.sign (Python) without expiry.
const PYTHON_VECTORS = [
    ['hello', 'secret', 'aGVsbG8..fWq4jxqaMCKOVQynnV5s3vNU93bfSRtZgxQdJ6kugHo'],
    ['::RSLV:{"a": "è € 🌍"}', 'k'.repeat(100),
        'OjpSU0xWOnsiYSI6ICLDqCDigqwg8J-MjSJ9..qdQQ21LXKPcBvcUZCCHYb05alK0JMyJjubN4SbKJ5RQ'],
    ['', 'x', '..6TNUjvOT1ZQE9mmwXE0VAiOU8m0TMkzC-CVqHMEFpk8'],
];

test('sign produces the same tokens as Python', () => {
    for (const [payload, key, token] of PYTHON_VECTORS) {
        assert.equal(sign(payload, key), token);
        assert.equal(verify(token, key), payload);
    }
});

test('the signature is the HMAC-SHA256 of the signed prefix', () => {
    for (const size of [0, 1, 55, 56, 63, 64, 65, 200, 1000]) {
        const payload = randomBytes(size).toString('latin1');
        const key = randomBytes(1 + size % 90).toString('hex');
        const token = sign(payload, key);
        const cut = token.lastIndexOf('.');
        const expected = createHmac('sha256', key).update(token.slice(0, cut)).digest('base64url');
        assert.equal(token.slice(cut + 1), expected);
        assert.equal(verify(token, key), payload);
    }
});

test('verify refuses a changed token, another key and a malformed token', () => {
    const token = sign('{"path": "/data"}', 'secret');
    const changed = sign('{"path": "/etc"}', 'secret').split('.')[0] + token.slice(token.indexOf('.'));
    assert.throws(() => verify(changed, 'secret'), SignatureError);
    assert.throws(() => verify(token, 'other'), SignatureError);
    assert.throws(() => verify('no-separator', 'secret'), SignatureError);
});

test('expiry is signed and checked', () => {
    const token = sign('hello', 'secret', 60);
    assert.equal(verify(token, 'secret'), 'hello');
    const realNow = Date.now;
    Date.now = () => realNow() + 61_000;
    try {
        assert.throws(() => verify(token, 'secret'), SignatureExpired);
    } finally {
        Date.now = realNow;
    }
});

test('an empty key and a nonpositive lifetime are refused', () => {
    assert.throws(() => sign('hello', ''), RangeError);
    assert.throws(() => verify('a..b', ''), RangeError);
    assert.throws(() => sign('hello', 'secret', 0), RangeError);
});

test('a bytes payload round-trips through verifyBytes', () => {
    const payload = new Uint8Array(deflateSync('{"path": "/data"}'));
    assert.deepEqual(verifyBytes(sign(payload, 'secret'), 'secret'), payload);
    assert.equal(sign('città', 'secret'), sign(new TextEncoder().encode('città'), 'secret'));
    assert.throws(() => verifyBytes(sign(payload, 'secret').slice(0, -2) + 'AA', 'secret'), SignatureError);
});
