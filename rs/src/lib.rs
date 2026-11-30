//! Utilities shared by Genro Rust applications.
pub mod kw;
pub mod uid;
pub use kw::Kwargs;
pub use uid::get_uuid;

#[cfg(feature = "dates")]
pub mod dates;
