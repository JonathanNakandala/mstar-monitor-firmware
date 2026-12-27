//! Fixed-value status registers and self-clearing masks of the plain register file, as `devices.py` lists them.
//!
//! These registers are scattered over the 0xA0000000 space, so they are not a contiguous [`emu_bus::Region`]: the
//! register layer consults [`fixed_read`] and [`self_clear_mask`] while serving a read. Every value is an
//! assumption chosen so the stock code takes its success path [I]; the reason sits beside each entry.

/// Delay timer status: always expired, delays take no time.
pub const TIMER_STATUS: u32 = 0xA000_5844;
/// DRAM controller training / self-test status: bit 15 means done.
pub const MIU_DONE: u32 = 0x8000;
/// DRAM controller status registers the boot code waits on.
pub const MIU_STATUS: [u32; 7] =
    [0xA024_4000, 0xA024_4A00, 0xA024_5400, 0xA024_41C0, 0xA024_44F0, 0xA024_4EF0, 0xA024_58F0];

/// Status registers the application waits on: `(address, value, why)`.
pub const STATUS: [(u32, u32, &str); 7] = [
    (0xA020_7509, 0x40, "bank 0x103a status bit 6: assumed 'ready', polled at 0x2da2b9"),
    (0xA020_7505, 0x10, "bank 0x103a status bit 4: assumed 'ready', polled at 0x241b7d"),
    (0xA000_13B8, 0x01, "status bit 0: assumed set, polled with a timeout at 0x246bf8"),
    (0xA000_1BB8, 0x01, "the same for the second instance"),
    (0xA020_501C, 0xF880, "FIFO status: 31 entries free and empty, polled at 0x2a8279/0x2a830f"),
    (0xA022_4018, 0x00, "I2C master status: no error flags; no bus or device is modelled"),
    (0xA022_4019, 0x02, "I2C master status: transfer complete"),
];

/// Command-busy bits the firmware sets itself and then waits to see cleared: `(address, mask)`. The first four are the
/// scaler command registers; the last is the gamma table port strobe (bit 3, polled until clear at 0x20a4a3).
pub const SELF_CLEARING: [(u32, u8); 5] =
    [(0xA020_5E09, 0x80), (0xA020_5E15, 0x80), (0xA020_5E21, 0x80), (0xA020_5E2D, 0x80), (0xA020_5FE0, 0x08)];

/// The value a read at exactly `address` returns whatever its width, if the register has a fixed value.
#[must_use]
pub fn fixed_read(address: u32) -> Option<u32> {
    if address == TIMER_STATUS {
        return Some(1);
    }
    if MIU_STATUS.contains(&address) {
        return Some(MIU_DONE);
    }
    STATUS.iter().find(|(a, _, _)| *a == address).map(|(_, v, _)| *v)
}

/// Bits of the byte at `address` that always read 0 (the boot's own strobes).
#[must_use]
pub fn self_clear_mask(address: u32) -> u8 {
    SELF_CLEARING.iter().find(|(a, _)| *a == address).map_or(0, |(_, m)| *m)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fixed_values_and_masks() {
        assert_eq!(fixed_read(TIMER_STATUS), Some(1));
        assert_eq!(fixed_read(0xA024_4A00), Some(0x8000));
        assert_eq!(fixed_read(0xA020_501C), Some(0xF880));
        assert_eq!(fixed_read(0xA000_0000), None);
        assert_eq!(self_clear_mask(0xA020_5FE0), 0x08);
        assert_eq!(self_clear_mask(0xA020_5E15), 0x80);
        assert_eq!(self_clear_mask(0xA020_5E16), 0);
    }
}
