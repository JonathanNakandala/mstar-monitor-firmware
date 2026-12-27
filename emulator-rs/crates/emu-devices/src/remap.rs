//! The two registers that switch the address map: low-memory remap (0xA0201F00) and the flash window base
//! (0xA0201F58). They latch what was written, and publish the resulting switch through a shared [`MapFlag`] that the
//! machine reads when it decides how to map low memory and 0xC0000000.

use crate::{Device, Region};
use emu_core::{Addr, EmuError, EmuResult, Width};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};

/// Register that, written with [`REMAP_VALUE`], makes low memory DRAM from now on.
pub const REMAP_CONTROL: u32 = 0xA020_1F00;
/// The one value the model accepts [C: stage 1 and 2 only ever write this].
pub const REMAP_VALUE: u32 = 0x2F;
/// Register enabling the flash window at 0xC0000000.
pub const WINDOW_BASE: u32 = 0xA020_1F58;
/// Written to turn the window on (0 turns it off).
pub const WINDOW_VALUE: u32 = 0xC000;

/// A boolean the device sets and the machine reads. Cloning shares the same flag.
#[derive(Clone, Debug, Default)]
pub struct MapFlag(Arc<AtomicBool>);

impl MapFlag {
    /// Current value.
    #[must_use]
    pub fn get(&self) -> bool {
        self.0.load(Ordering::Relaxed)
    }

    fn set(&self, v: bool) {
        self.0.store(v, Ordering::Relaxed);
    }
}

fn latch4(bytes: &mut [u8; 4], offset: u32, width: Width, value: u32) -> EmuResult<()> {
    let n = width.bytes();
    let at = offset as usize;
    let end = at.checked_add(n).filter(|e| *e <= 4);
    let Some(end) = end else { return Err(EmuError::BadAccess { addr: Addr::new(offset), width }) };
    if let Some(dst) = bytes.get_mut(at..end) {
        dst.copy_from_slice(value.to_le_bytes().get(..n).unwrap_or(&[]));
    }
    Ok(())
}

fn read4(bytes: [u8; 4], offset: u32, width: Width) -> EmuResult<u32> {
    let at = offset as usize;
    let part = at.checked_add(width.bytes()).and_then(|e| bytes.get(at..e));
    let part = part.ok_or(EmuError::BadAccess { addr: Addr::new(offset), width })?;
    Ok(part.iter().enumerate().fold(0, |v, (i, b)| v | u32::from(*b) << (8 * i)))
}

macro_rules! switch_device {
    ($name:ident, $base:expr, $doc:literal) => {
        #[doc = $doc]
        #[derive(Debug, Default)]
        pub struct $name {
            bytes: [u8; 4],
            flag: MapFlag,
        }

        impl $name {
            /// A device with the flag off.
            #[must_use]
            pub fn new() -> Self {
                Self::default()
            }

            /// The shared flag the machine reads.
            #[must_use]
            pub fn flag(&self) -> MapFlag {
                self.flag.clone()
            }
        }

        impl Device for $name {
            fn base(&self) -> Addr {
                Addr::new($base)
            }

            fn snapshot(&self) -> Vec<u8> {
                let mut v = self.bytes.to_vec();
                v.push(u8::from(self.flag.get()));
                v
            }

            fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
                let [a, b, c, d, f] = *data else {
                    return Err(EmuError::InvalidImage("switch device snapshot must be 5 bytes".into()));
                };
                self.bytes = [a, b, c, d];
                self.flag.set(f != 0);
                Ok(())
            }
        }
    };
}

switch_device!(
    RemapControl,
    REMAP_CONTROL,
    "Low-memory remap register: `0x2F` switches low memory from flash to DRAM."
);
switch_device!(
    FlashWindowBase,
    WINDOW_BASE,
    "Flash window base: `0xC000` makes flash readable at 0xC0000000, 0 hides it."
);

impl Region for RemapControl {
    fn size(&self) -> u32 {
        4
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        read4(self.bytes, offset, width)
    }

    /// The bytes latch first; any value but 0x2F at offset 0 is then refused.
    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        latch4(&mut self.bytes, offset, width, value)?;
        if offset == 0 {
            if value != REMAP_VALUE {
                return Err(EmuError::UnknownRegister(Addr::new(REMAP_CONTROL)));
            }
            self.flag.set(true);
        }
        Ok(())
    }
}

impl Region for FlashWindowBase {
    fn size(&self) -> u32 {
        4
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        read4(self.bytes, offset, width)
    }

    /// Only 0 and `0xC000` are accepted at offset 0.
    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        latch4(&mut self.bytes, offset, width, value)?;
        if offset == 0 {
            if value != 0 && value != WINDOW_VALUE {
                return Err(EmuError::UnknownRegister(Addr::new(WINDOW_BASE)));
            }
            self.flag.set(value == WINDOW_VALUE);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn remap_accepts_only_its_value_and_latches_either_way() {
        let mut r = RemapControl::new();
        let flag = r.flag();
        assert!(!flag.get());
        assert!(r.write(0, Width::Word, 0x30).is_err());
        assert_eq!(r.read(0, Width::Word), Ok(0x30));
        assert!(!flag.get());
        r.write(0, Width::Word, REMAP_VALUE).unwrap();
        assert!(flag.get());
    }

    #[test]
    fn window_toggles_and_snapshots() {
        let mut w = FlashWindowBase::new();
        let flag = w.flag();
        w.write(0, Width::Word, WINDOW_VALUE).unwrap();
        assert!(flag.get());
        let snap = w.snapshot();
        w.write(0, Width::Word, 0).unwrap();
        assert!(!flag.get());
        assert!(w.write(0, Width::Word, 1).is_err());
        w.restore(&snap).unwrap();
        assert!(flag.get());
        assert_eq!(w.read(0, Width::Half), Ok(WINDOW_VALUE));
        assert!(w.restore(&snap[..3]).is_err());
    }
}
