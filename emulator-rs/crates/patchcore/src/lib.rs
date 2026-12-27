//! Port of the link, layout and check core of `compiler/patchkit/patch.py`.
//!
//! Python stays the tool in use. This crate is compared with it output for output
//! (`patchkit/rustcmp.py`). Not ported: the call-shape check (`shapes.py`), vector generation,
//! the key walk and the flash sector count.

// Short names follow the Python they are compared with.
#![allow(clippy::many_single_char_names, clippy::similar_names)]

pub mod apply;
pub mod json;
pub mod link;
pub mod lint;
pub mod plan;
pub mod stock;
pub mod text;
pub mod tools;
pub mod verdict;

/// Run-time address of application offset 0.
pub const APP_BASE: i64 = 0x20_3800;
/// The stock heap break word.
pub const HEAP_WORD: i64 = 0x46_9CD4;
/// Its stock value.
pub const HEAP_BASE: i64 = 0x53_24F0;
/// The one value a patch may raise it to (`fwtool.module.NEW_BREAK`).
pub const HEAP_RESERVE: i64 = 0x54_24F0;
/// Start of the zero stretch of the application.
pub const CAVE: i64 = 0x37_5000;
/// End of the zero stretch.
pub const CAVE_END: i64 = 0x37_72B8;
/// Board name passed to the compiler and assembler.
pub const BOARD: &str = "dell-up2718q";

/// The build was refused or could not run; the text is the same as `patch.py` prints where the
/// comparison can see it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Refused(pub String);

impl std::fmt::Display for Refused {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for Refused {}

impl From<std::io::Error> for Refused {
    fn from(e: std::io::Error) -> Self {
        Self(e.to_string())
    }
}

impl From<serde_json::Error> for Refused {
    fn from(e: serde_json::Error) -> Self {
        Self(e.to_string())
    }
}

/// Result of every fallible step.
pub type Result<T> = std::result::Result<T, Refused>;

/// `Err(Refused(..))` with a formatted message.
#[macro_export]
macro_rules! refuse {
    ($($t:tt)*) => {
        return Err($crate::Refused(format!($($t)*)))
    };
}
