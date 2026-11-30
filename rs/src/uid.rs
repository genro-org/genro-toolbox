// Copyright 2025 Softwell S.r.l. - Genropy Team
// SPDX-License-Identifier: Apache-2.0

//! Sortable Genro identifiers, matching genro_toolbox.uid.
use std::time::{SystemTime, UNIX_EPOCH};

const ALPHABET: &[u8; 62] = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz";
const EPOCH_US: i128 = 1_735_689_600_000_000;

fn encode_base62(mut value: i128, out: &mut [u8]) {
    for digit in out.iter_mut().rev() {
        *digit = ALPHABET[value.rem_euclid(62) as usize];
        value = value.div_euclid(62);
    }
}

fn from_parts(unix_seconds: f64, random: [u8; 9]) -> String {
    let timestamp = (unix_seconds * 1_000_000.0) as i128 - EPOCH_US;
    let mut bytes = [0_u8; 16];
    bytes[7..].copy_from_slice(&random);
    let mut result = [b'Z'; 22];
    encode_base62(timestamp, &mut result[1..10]);
    encode_base62(i128::from_be_bytes(bytes), &mut result[10..]);
    String::from_utf8(result.to_vec()).expect("base62 is ASCII")
}

/// Z, nine base62 digits of microseconds since 2025-01-01, and twelve
/// base62 digits from nine random bytes supplied by the operating system.
pub fn get_uuid() -> Result<String, getrandom::Error> {
    let now = SystemTime::now().duration_since(UNIX_EPOCH);
    let seconds = match now {
        Ok(t) => t.as_nanos() as f64 / 1e9,
        Err(e) => -(e.duration().as_nanos() as f64 / 1e9),
    };
    let mut random = [0; 9];
    getrandom::fill(&mut random)?;
    Ok(from_parts(seconds, random))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn python_uid_vectors() {
        // get_uuid() from the Python checkout with fixed time.time and os.urandom.
        assert_eq!(
            from_parts(1735689600.0, [0, 0, 0, 0, 0, 0, 0, 0, 0]),
            "Z000000000000000000000"
        );
        assert_eq!(
            from_parts(
                1735689599.999999,
                [255, 255, 255, 255, 255, 255, 255, 255, 255]
            ),
            "ZzzzzzzzzzSkYaaiXSSTS3"
        );
        assert_eq!(
            from_parts(1795942332.123456, [0, 1, 2, 3, 4, 5, 6, 7, 8]),
            "Z0H6mYNdPk005McJmDgrvc"
        );
        assert_eq!(
            from_parts(1735689600.000062, [174, 229, 114, 14, 232, 48, 104, 16, 0]),
            "Z000000010000000000000"
        );
    }
}
