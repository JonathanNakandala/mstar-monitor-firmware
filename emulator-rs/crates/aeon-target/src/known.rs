//! `Known<T>`: a value with evidence, or `Unknown`. Unknown is data; it never turns into a default.

/// A value the data states, or the absence of evidence.
#[derive(Clone, Debug, PartialEq, Eq, Default)]
pub enum Known<T> {
    /// The data states this value.
    Known(T),
    /// No evidence (JSON `null`, a `{"status": "unknown"}` object, or a missing key).
    #[default]
    Unknown,
}

impl<T> Known<T> {
    /// The value, if stated.
    #[must_use]
    pub const fn known(&self) -> Option<&T> {
        match self {
            Self::Known(v) => Some(v),
            Self::Unknown => None,
        }
    }

    /// True when there is no evidence.
    #[must_use]
    pub const fn is_unknown(&self) -> bool {
        matches!(self, Self::Unknown)
    }

    /// The stated value or an error naming what was needed (a tool that needs it refuses, it does not guess).
    ///
    /// # Errors
    /// The value is unknown.
    pub fn require(&self, what: &str) -> Result<&T, crate::TargetError> {
        self.known().ok_or_else(|| crate::TargetError(format!("{what} is unknown")))
    }
}

/// Evidence tag: confirmed, inferred, unknown.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Tag {
    /// Confirmed.
    C,
    /// Inferred.
    I,
    /// Unknown.
    U,
}

/// Status of a data group.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum Status {
    /// Measured on the board.
    Measured,
    /// Inferred from other evidence.
    Inferred,
    /// Nothing known.
    #[default]
    Unknown,
}
