//! The two failure classes the exit code distinguishes.

use emu_core::EmuError;
use std::fmt;

/// Bad arguments or unreadable input: exit 2.
#[derive(Debug)]
pub struct Usage(pub String);

impl fmt::Display for Usage {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for Usage {}

/// The emulation stopped with an error: exit 1. Carries where, so the message names the address.
#[derive(Debug)]
pub struct Stop {
    /// The emulator's error.
    pub error: EmuError,
    /// Program counter when it stopped (none for the 8051 runs, which carry no address).
    pub pc: Option<u32>,
    /// Instructions executed when it stopped.
    pub icount: u64,
}

impl fmt::Display for Stop {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self.pc {
            Some(pc) => write!(f, "emulation stopped: {} (pc {pc:#010x}, icount {})", self.error, self.icount),
            None => write!(f, "emulation stopped: {}", self.error),
        }
    }
}

impl std::error::Error for Stop {}

/// Shorthand for a usage failure.
pub fn usage(text: impl Into<String>) -> anyhow::Error {
    anyhow::Error::new(Usage(text.into()))
}

/// 1 for an emulation stop, 2 for everything else.
pub fn exit_code(e: &anyhow::Error) -> u8 {
    if e.downcast_ref::<Stop>().is_some() { 1 } else { 2 }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn classes_map_to_exit_codes() {
        let stop = anyhow::Error::new(Stop { error: EmuError::Stuck("x".into()), pc: Some(0x100), icount: 3 });
        assert_eq!(exit_code(&stop), 1);
        assert_eq!(exit_code(&usage("bad")), 2);
        assert!(stop.to_string().contains("0x00000100"));
    }
}
