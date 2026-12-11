export * from './dates/index.js';
/** Generate a 22-character Genro ID using the system clock and Web Crypto. */
export function getUuid(): string;

/** The token is malformed or its signature does not match. */
export class SignatureError extends Error {}
/** The signature is valid but the token's expiry has passed. */
export class SignatureExpired extends SignatureError {}
/** Sign a payload with HMAC-SHA256, optionally giving it a lifetime in seconds. */
export function sign(payload: string | Uint8Array, key: string, expiresIn?: number | null): string;
/** Verify a token produced by sign() and return its payload as text. */
export function verify(token: string, key: string): string;
/** Verify a token produced by sign() and return its payload as bytes. */
export function verifyBytes(token: string, key: string): Uint8Array;
