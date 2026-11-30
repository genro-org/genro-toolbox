//! Named arguments whose value type is chosen by the receiving API.
//!
//! ```
//! use genro_toolbox::{kw, Kwargs};
//! use std::time::Duration;
//! let timeouts: Kwargs<Duration> = kw! { connect: Duration::from_secs(2) };
//! assert_eq!(timeouts[0], ("connect", Duration::from_secs(2)));
//! ```
//!
//! ```compile_fail
//! use genro_toolbox::{kw, Kwargs};
//! let args: Kwargs<i32> = kw! { limit: 1, limit: 2 };
//! ```

/// Ordered keyword/value pairs. An API can use a native type or an enum of accepted types.
pub type Kwargs<V> = Vec<(&'static str, V)>;

#[doc(hidden)]
pub const fn keyword(spelling: &'static str) -> &'static str {
    match spelling.as_bytes() {
        [b'r', b'#', ..] => spelling.split_at(2).1,
        _ => spelling,
    }
}

// Called in a const context in the consuming crate, including on stable Rust.
#[doc(hidden)]
pub const fn check_names(keys: &[&str]) {
    let mut i = 0;
    while i < keys.len() {
        let mut j = 0;
        while j < i {
            assert!(!same_name(keys[i], keys[j]), "duplicate keyword argument");
            j += 1;
        }
        i += 1;
    }
}

const fn same_name(a: &str, b: &str) -> bool {
    let (a, b) = (a.as_bytes(), b.as_bytes());
    if a.len() != b.len() {
        return false;
    }
    let mut pos = 0;
    while pos < a.len() {
        if a[pos] != b[pos] {
            return false;
        }
        pos += 1;
    }
    true
}

#[macro_export]
macro_rules! kw {
    ($($key:ident : $value:expr),* $(,)?) => {{
        const _: () = $crate::kw::check_names(&[$($crate::kw::keyword(stringify!($key))),*]);
        $crate::Kwargs::from([$( ($crate::kw::keyword(stringify!($key)), ::core::convert::Into::into($value)) ),*])
    }};
}
