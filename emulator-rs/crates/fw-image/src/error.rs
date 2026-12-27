//! One error type; each variant stands for one Python exception class.

/// Why an image was refused. [`Error::class`] names the Python exception.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum Error {
    /// `firmware.ImageError`.
    #[error("{0}")]
    Image(String),
    /// `loader_emu.WouldNotBoot`.
    #[error("{0}")]
    WouldNotBoot(String),
    /// `struct.error`: a word lies outside the image. The text is not Python's.
    #[error("a structure lies outside the image")]
    Short,
    /// `module.ModuleError`.
    #[error("{0}")]
    Module(String),
    /// A module header field out of range (`pydantic.ValidationError`).
    #[error("bad module header: {0}")]
    Header(String),
    /// `slots.SlotError`.
    #[error("{0}")]
    Slot(String),
}

impl Error {
    /// The Python exception class.
    #[must_use]
    pub fn class(&self) -> &'static str {
        match self {
            Self::Image(_) => "ImageError",
            Self::WouldNotBoot(_) => "WouldNotBoot",
            Self::Short => "error",
            Self::Module(_) => "ModuleError",
            Self::Header(_) => "ValidationError",
            Self::Slot(_) => "SlotError",
        }
    }
}
