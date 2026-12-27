//! Registers outside the HDMI receiver that a run starting with an HDMI input selected touches in its first ticks, and that
//! the strict table (`registers.json`) lacks. The reference emulator lists the same bytes in `documented.py` (`BOOT`; the
//! device model serves their values); Rust has no such table, so the scenario of an HDMI row owns them as plain latches
//! (the latch answers: a read gives what was written, 0 before) and the strict run of the lock row stays clean. The two
//! lists were identical (first byte, last byte, tag and text). Found from the stack walk of the Python lock run and the Rust learn run; the earlier list identified the last three from the listing.
//! Tags: [C] the code that touches them is named in the index, [U] unknown.

/// One documented range of RIU bytes.
#[derive(Clone, Copy, Debug)]
pub struct Documented {
    /// First byte.
    pub first: u32,
    /// Last byte.
    pub last: u32,
    /// Evidence tag.
    pub tag: char,
    /// What it is.
    pub what: &'static str,
}

/// The ranges. Handles: `0xA0000000 + 2h - (h & 1)`.
pub const BOOT: &[Documented] = &[
    Documented {
        first: 0xA020_5E09,
        last: 0xA020_5E09,
        tag: 'C',
        what: "XC window handle 0x102f05: data port 0 of the overdrive table SRAM load (overdrive_table_load, label 0x21b164)",
    },
    Documented {
        first: 0xA020_5E15,
        last: 0xA020_5E15,
        tag: 'C',
        what: "XC window handle 0x102f0b: data port 1 of the overdrive table SRAM load",
    },
    Documented {
        first: 0xA020_5E21,
        last: 0xA020_5E21,
        tag: 'C',
        what: "XC window handle 0x102f11: data port 2 of the overdrive table SRAM load",
    },
    Documented {
        first: 0xA020_5E2D,
        last: 0xA020_5E2D,
        tag: 'C',
        what: "XC window handle 0x102f17: data port 3 of the overdrive table SRAM load",
    },
    Documented {
        first: 0xA020_7509,
        last: 0xA020_7509,
        tag: 'C',
        what: "handle 0x103a85: indirect port of the DP receiver analog trim (dprx_analog_trim_apply label 0x214085, one-byte non-volatile store read 0x2da280 polls bit 6 at 0x2da2b9)",
    },
    Documented {
        first: 0xA020_501C,
        last: 0xA020_501C,
        tag: 'C',
        what: "handle 0x102a0e (16 bit): graphics-engine status word, read at base + 0x501c: bits 15:11 = free queue entries, (bits & 0xf8) == 0x80 = idle; polled by ge_wait_queue_space (label 0x2a49a9, read at 0x2a8247/0x2a8260/0x2a8279) and ge_wait_idle (0x2a830f), first read about tick 1780 of a run [C code and run]",
    },
    Documented {
        first: 0xA022_4018,
        last: 0xA022_4019,
        tag: 'C',
        what: "handle 0x11200c (16 bit): AUX channel status of the DisplayPort transmit port 2 = 0x111e0c + 2 * 0x100: low nibble of the first byte = error flags (0x21d70a), bit 1 of the second = reply received (0x21d6ec), polled by panel_dp_aux_read (label 0x21868d, read at 0x21bf0f/0x21bf18) [C code and run; 0 / 2 reads as a good reply: I]",
    },
];

/// Every byte of [`BOOT`].
#[must_use]
pub fn bytes() -> Vec<u32> {
    BOOT.iter().flat_map(|d| d.first..=d.last).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_ranges_do_not_overlap_and_are_not_hdmi_registers() {
        let all = bytes();
        let mut sorted = all.clone();
        sorted.sort_unstable();
        sorted.dedup();
        assert_eq!(sorted.len(), all.len());
        assert!(all.iter().all(|a| !(0xA02E_0000..0xA02E_8000).contains(a)));
    }
}
