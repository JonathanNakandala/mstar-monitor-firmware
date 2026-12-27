//! Read-only input measurement registers the OSD input-timing line reads on the first `menu` press.
//!
//! `osd_draw_input_timing` (label 0x258ee4) draws the resolution of the active input. To do so it reads, through the
//! stock helpers `capture_active_width` (0x21e35e), `capture_span_24_28` (0x21cef9) and the `DisplayPort` MSA getter
//! `dp_msa_field_read` (0x212dd3):
//!
//! * the capture window of pipe 1: four 16-bit registers at words 0x24, 0x26, 0x28 and 0x2a of bank 0x1302 (vertical
//!   start, horizontal start, vertical end, horizontal end; the helpers subtract start from end, add one and scale by
//!   the source multipliers). The same block of pipe 0 is bank 0x1304 at 0xA0260840.., which the 4K60 overlay of
//!   [`crate::inputsignal`] already serves under the same names [C];
//! * the MSA active width of `DisplayPort` receiver 0: word 0x6c of bank 0x161d, the receiver-0 twin of the rx1 row at
//!   0xA02C3CD8 in the overlay (receivers are 0x200 bytes apart) [C].
//!
//! All five are 16 bit, read through `riu_read_u16` (two byte reads, high byte first). Nothing in the application
//! writes them (they are measurement results). With no input signal attached there is nothing measured, so a read
//! returns 0 [I]: the strict table lists them as read-only latches (`emu-bus/data/rust_documented.tsv`), which is that
//! value. The learn lab served the same 0 (2848 rows learned, these ten bytes being the only ones outside the table).
//! No value for a real source is claimed here; the 4K60 overlay rows for pipe 0 are the only measured-format [C] data.
//! Evidence tags: [C] code or run, [I] inferred, [U] unknown.

/// One 16-bit register: `(low byte address, evidence, what)`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Reg {
    /// RIU address of the low byte (the high byte follows).
    pub address: u32,
    /// Handle the firmware passes to `riu_read_u16`: `bank << 8 | word`.
    pub handle: u32,
    /// Evidence of the meaning.
    pub tag: char,
    /// What it is.
    pub what: &'static str,
}

/// Value of every register while no input signal is attached [I].
pub const NO_SIGNAL: u16 = 0;

/// The registers, in the order the OSD code reads them.
pub const REGS: [Reg; 5] = [
    Reg {
        address: 0xA026_0448,
        handle: 0x13_0224,
        tag: 'I',
        what: "pipe 1 capture window, vertical start (word 0x24): read by capture_span_24_28 [C run]",
    },
    Reg {
        address: 0xA026_044C,
        handle: 0x13_0226,
        tag: 'I',
        what: "pipe 1 capture window, horizontal start (word 0x26): read by capture_active_width [C run]",
    },
    Reg {
        address: 0xA026_0450,
        handle: 0x13_0228,
        tag: 'I',
        what: "pipe 1 capture window, vertical end (word 0x28): read by capture_span_24_28 [C run]",
    },
    Reg {
        address: 0xA026_0454,
        handle: 0x13_022A,
        tag: 'I',
        what: "pipe 1 capture window, horizontal end (word 0x2a): read by capture_active_width [C run]",
    },
    Reg {
        address: 0xA02C_3AD8,
        handle: 0x16_1D6C,
        tag: 'I',
        what: "DisplayPort receiver 0 MSA active width (word 0x6c): dp_msa_field_read(port 0) [C run]",
    },
];

/// The register whose low or high byte is `address`, if it is one of [`REGS`].
#[must_use]
pub fn find(address: u32) -> Option<&'static Reg> {
    REGS.iter().find(|r| address == r.address || address == r.address + 1)
}

/// The RIU address of a handle (`0xA0000000 + 2h - (h & 1)`, the encoding of `riu_read_u8`) [C].
#[must_use]
pub const fn address_of(handle: u32) -> u32 {
    0xA000_0000 + 2 * handle - (handle & 1)
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_bus::{DocumentedData, Kind};

    #[test]
    fn handles_match_addresses() {
        for r in REGS {
            assert_eq!(address_of(r.handle), r.address, "{:#x}", r.handle);
            assert_eq!(address_of(r.handle + 1), r.address + 1);
        }
    }

    #[test]
    fn strict_table_lists_exactly_these_bytes_read_only() {
        let docs = DocumentedData::embedded();
        let allowed = |a: u32, k: Kind| docs.ranges.iter().any(|d| d.allows(a, k, 0));
        for r in REGS {
            for a in [r.address, r.address + 1] {
                assert!(allowed(a, Kind::Read), "{a:#x} read");
                assert!(!allowed(a, Kind::Write), "{a:#x} write");
                assert!(find(a).is_some());
            }
            assert!(!allowed(r.address + 2, Kind::Read), "{:#x} must stay unknown", r.address + 2);
        }
    }

    #[test]
    fn pipe_zero_twin_is_in_the_signal_overlay() {
        // 0xA0260848 + 0x400 = this block: the overlay names the pipe 0 words the same way.
        let rows = crate::inputsignal::displayport_4k60();
        for r in &REGS[..4] {
            assert!(rows.iter().any(|x| x.address == r.address + 0x400), "{:#x}", r.address);
        }
    }
}
