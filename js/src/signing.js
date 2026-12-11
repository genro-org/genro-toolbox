// Copyright 2026 Softwell S.r.l. - Genro Team
// SPDX-License-Identifier: Apache-2.0

/**
 * HMAC-signed payloads with optional expiry. Translation of
 * genro_toolbox/signing.py: same token layout, same names, same errors.
 *
 * Token layout, three base64url fields joined by ".":
 *
 *     <payload>.<expiry>.<signature>
 *
 * The signature is HMAC-SHA256 over the encoded "<payload>.<expiry>" prefix.
 * A payload can be text or bytes. Text is signed as its UTF-8 bytes; verify()
 * returns text and verifyBytes() returns the bytes, for example a compressed payload.
 * The functions are synchronous and use no platform crypto module, so they run
 * in Node, Bun, browsers and Workers alike. Keep the key on the server.
 */

const SEPARATOR = '.';
const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8', {fatal: true});

/** The token is malformed or its signature does not match. */
export class SignatureError extends Error {
    constructor(message) {
        super(message);
        this.name = 'SignatureError';
    }
}

/** The signature is valid but the token's expiry has passed. */
export class SignatureExpired extends SignatureError {
    constructor(message) {
        super(message);
        this.name = 'SignatureExpired';
    }
}

// SHA-256 (FIPS 180-4) round constants.
const K = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

/** Return the SHA-256 digest of bytes. */
function sha256(bytes) {
    const length = bytes.length;
    const padded = new Uint8Array(((length + 9 + 63) >> 6) << 6);
    padded.set(bytes);
    padded[length] = 0x80;
    const view = new DataView(padded.buffer);
    view.setUint32(padded.length - 8, Math.floor(length / 0x20000000));
    view.setUint32(padded.length - 4, (length << 3) >>> 0);
    const hash = new Uint32Array([
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ]);
    const w = new Uint32Array(64);
    const rotr = (x, n) => (x >>> n) | (x << (32 - n));
    for (let offset = 0; offset < padded.length; offset += 64) {
        for (let i = 0; i < 16; i++) w[i] = view.getUint32(offset + i * 4);
        for (let i = 16; i < 64; i++) {
            const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
            const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
            w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
        }
        let [a, b, c, d, e, f, g, h] = hash;
        for (let i = 0; i < 64; i++) {
            const t1 = (h + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) >>> 0;
            const t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
            h = g; g = f; f = e; e = (d + t1) >>> 0;
            d = c; c = b; b = a; a = (t1 + t2) >>> 0;
        }
        hash[0] += a; hash[1] += b; hash[2] += c; hash[3] += d;
        hash[4] += e; hash[5] += f; hash[6] += g; hash[7] += h;
    }
    const digest = new Uint8Array(32);
    const out = new DataView(digest.buffer);
    hash.forEach((value, i) => out.setUint32(i * 4, value));
    return digest;
}

/** Return the HMAC-SHA256 (RFC 2104) of message with key, both bytes. */
function hmacSha256(key, message) {
    const block = new Uint8Array(64);
    block.set(key.length > 64 ? sha256(key) : key);
    const inner = new Uint8Array(64 + message.length);
    const outer = new Uint8Array(64 + 32);
    for (let i = 0; i < 64; i++) {
        inner[i] = block[i] ^ 0x36;
        outer[i] = block[i] ^ 0x5c;
    }
    inner.set(message, 64);
    outer.set(sha256(inner), 64);
    return sha256(outer);
}

/** Encode bytes as unpadded base64url. */
function b64Encode(raw) {
    let binary = '';
    for (const byte of raw) binary += String.fromCharCode(byte);
    return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

/** Decode unpadded base64url back to bytes. */
function b64Decode(text) {
    const binary = atob(text.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat(-text.length & 3));
    return Uint8Array.from(binary, char => char.charCodeAt(0));
}

/** Return the HMAC-SHA256 of the signed prefix, as base64url. */
function signature(signedPart, key) {
    return b64Encode(hmacSha256(encoder.encode(key), encoder.encode(signedPart)));
}

/** Compare two strings in time that depends only on their length. */
function compareDigest(a, b) {
    if (a.length !== b.length) return false;
    let diff = 0;
    for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
    return diff === 0;
}

/**
 * Sign a payload, optionally giving it a lifetime.
 * @param {string|Uint8Array} payload - The text or bytes to protect. Any content is allowed.
 * @param {string} key - Secret key. Keep it server-side.
 * @param {number|null} [expiresIn] - Lifetime in seconds. null means no expiry.
 * @returns {string} The signed token.
 */
export function sign(payload, key, expiresIn = null) {
    if (!key) throw new RangeError('A non-empty key is required to sign a payload.');
    if (expiresIn !== null && !(expiresIn > 0)) {
        throw new RangeError(`expiresIn must be a positive number of seconds, got ${expiresIn}.`);
    }
    const expiry = expiresIn === null ? ''
        : b64Encode(encoder.encode(String(Math.floor(Date.now() / 1000) + Math.trunc(expiresIn))));
    const raw = payload instanceof Uint8Array ? payload : encoder.encode(payload);
    const signedPart = `${b64Encode(raw)}${SEPARATOR}${expiry}`;
    return `${signedPart}${SEPARATOR}${signature(signedPart, key)}`;
}

/**
 * Verify a token and return its payload as text.
 * @param {string} token - A token produced by sign().
 * @param {string} key - The same secret key used to sign.
 * @returns {string} The original payload, decoded as UTF-8.
 * @throws {SignatureExpired} Signature valid, but the token has expired.
 * @throws {SignatureError} Malformed token, or signature mismatch.
 */
export function verify(token, key) {
    return decoder.decode(verifyBytes(token, key));
}

/**
 * Verify a token and return its payload as bytes.
 * @param {string} token - A token produced by sign().
 * @param {string} key - The same secret key used to sign.
 * @returns {Uint8Array} The original payload bytes.
 * @throws {SignatureExpired} Signature valid, but the token has expired.
 * @throws {SignatureError} Malformed token, or signature mismatch.
 */
export function verifyBytes(token, key) {
    if (!key) throw new RangeError('A non-empty key is required to verify a token.');
    const cut = token.lastIndexOf(SEPARATOR);
    if (cut < 0) throw new SignatureError("Malformed token: expected three '.'-separated fields.");
    const signedPart = token.slice(0, cut);
    if (!compareDigest(signature(signedPart, key), token.slice(cut + 1))) {
        throw new SignatureError('Signature does not match: the token was not produced with this key.');
    }
    const split = signedPart.indexOf(SEPARATOR);
    if (split < 0) throw new SignatureError("Malformed token: expected three '.'-separated fields.");
    const encodedPayload = signedPart.slice(0, split);
    const encodedExpiry = signedPart.slice(split + 1);
    if (encodedExpiry) {
        // Signed, so a non-numeric expiry means the token was built wrong.
        const expiry = decoder.decode(b64Decode(encodedExpiry));
        if (!/^[0-9]+$/.test(expiry)) {
            throw new SignatureError(`Malformed token: expiry '${expiry}' is not a timestamp.`);
        }
        // Compare against the untruncated clock, as the Python version.
        if (Number(expiry) < Date.now() / 1000) throw new SignatureExpired('Token has expired.');
    }
    return b64Decode(encodedPayload);
}
