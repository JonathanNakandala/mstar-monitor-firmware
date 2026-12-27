//! The error of every parse and check: the path of the field and what is wrong with it.

use std::fmt;

/// A validation error naming the JSON path (`$.signals.uhd.depth`) of the field.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SourceError {
    /// Path of the field, `$` for the whole document.
    pub path: String,
    /// What is wrong.
    pub message: String,
}

impl fmt::Display for SourceError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}: {}", self.path, self.message)
    }
}

impl std::error::Error for SourceError {}

/// Result of the crate.
pub type Result<T> = std::result::Result<T, SourceError>;

/// Builds an error.
pub(crate) fn err(path: impl Into<String>, message: impl Into<String>) -> SourceError {
    SourceError { path: path.into(), message: message.into() }
}
