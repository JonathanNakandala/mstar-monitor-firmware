//! Every way the emulator refuses to guess. The reference emulator's `errors.py` has the same set, as one exception
//! hierarchy under `EmulationStop`; here they are one enum so callers match exhaustively. All of them stop the run.

use crate::{Addr, Width};

/// Result alias used across the workspace.
pub type EmuResult<T> = Result<T, EmuError>;

/// The emulator met something it has no stated assumption for, or was misused.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum EmuError {
    /// A memory access outside every modelled region.
    #[error("no memory at {addr} ({width:?})")]
    BadAccess {
        /// Address accessed.
        addr: Addr,
        /// Width accessed.
        width: Width,
    },
    /// A store to flash, which is read-only.
    #[error("store to read-only memory at {0}")]
    ReadOnlyStore(Addr),
    /// A halfword or word access at an odd address.
    #[error("misaligned {width:?} access at {addr}")]
    Misaligned {
        /// Address accessed.
        addr: Addr,
        /// Width accessed.
        width: Width,
    },
    /// A hardware register or SPR with no stated assumption.
    #[error("unknown register {0}")]
    UnknownRegister(Addr),
    /// An instruction word the decoder does not know.
    #[error("unknown instruction {raw:#010x} at {pc}")]
    UnknownInstruction {
        /// Where it was fetched.
        pc: Addr,
        /// The bytes, little-endian, zero-extended.
        raw: u32,
    },
    /// A poll or loop the model would never leave.
    #[error("stuck: {0}")]
    Stuck(String),
    /// The stage 2 CRC loop was started and never completes.
    #[error("crc loop: {0}")]
    CrcLoop(String),
    /// A load from a register taken never to complete.
    #[error("load from {0} never completes")]
    BusHang(Addr),
    /// A general-purpose register number of 32 or more.
    #[error("register index {0} out of range")]
    BadRegister(u8),
    /// A flash image or snapshot that is the wrong size or shape.
    #[error("invalid image: {0}")]
    InvalidImage(String),
    /// A caller broke an API contract (for example an unknown handle at the FFI boundary).
    #[error("invalid argument: {0}")]
    InvalidArgument(String),
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn messages_carry_the_address() {
        let e = EmuError::BadAccess { addr: Addr::new(0x1234), width: Width::Word };
        assert_eq!(e.to_string(), "no memory at 0x00001234 (Word)");
    }
}
