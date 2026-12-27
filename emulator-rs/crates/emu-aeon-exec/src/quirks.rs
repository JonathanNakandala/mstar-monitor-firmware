//! Switches for places where the reference emulator and the vendor tools disagree.
//!
//! The reference emulator stays the reference, so the default of most switches reproduces Python; turning one on gives
//! the vendor-table meaning instead. Exceptions: measurements made `bg_bnf_is_vendor` default on, and earlier work made `mul_sets_high` default on.
//! Each switch is documented with its evidence.

/// Reference-versus-vendor switches (all false except `bg_bnf_is_vendor`, `mul_sets_high` and `sr_flag_mirror`, which are on by default).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[allow(clippy::struct_excessive_bools)] // independent on/off switches, one per quirk
pub struct Quirks {
    /// `bg.bnf` (opcode 0x35, low bits 111): the vendor table says branch if F is clear, the Python SLEIGH module calls
    /// it `b111` and branches if `rD == rA` [C: `emu-aeon-decode` task A; five instances in the application image].
    /// Default ON (vendor assembler and simulator evidence [C]; silicon [U]);
    /// off gives the reference emulator's `rD == rA` reading.
    pub bg_bnf_is_vendor: bool,
    /// `bn.mul` (signed): the override in `translate.py` intends to write the high word of the product to SPR 0x2808
    /// like `bn.mulu`, but it is keyed on the mnemonic `bn.mul` while the SLEIGH module calls the instruction `bn.muls`,
    /// so in Python it never runs and the high word is not written [C]. Default ON: vendor GCC
    /// emits `bn.mul` then `bg.mfspr1 rD,0x2808` to read the high word [C: corpus, 66 Rust-vs-vendor-simulator diffs
    /// on `mulwide_s`/`mulhi_i32` with it off, 0 with it on]. Off gives the reference emulator's reading (high SPR not written).
    pub mul_sets_high: bool,
    /// `bg.bf` offset width. Default (false): the Rust executor's reading, the vendor table's 23-bit signed byte offset
    /// (bits 3..25) [C: `tables/bg_0.rs`; differs from the reference emulator by design, `insn_allowlist.txt`]. On: the Python
    /// SLEIGH module's 13 bits (bits 3..15). Which one the silicon uses is [U] (no `bg.bf` in real code in any
    /// image), so no default is chosen here. The two readings agree for offsets within +-4 KiB.
    pub bg_bf_is_13_bit: bool,
    /// `bg.mtspr1`: the reference emulator turns the SLEIGH store into a 32-bit memory store at address n (the SPR number)
    /// and writes no SPR [C]. Default (false): the Rust core writes SPR n like `bg.mfspr1` reads it. On: the
    /// memory store (no SPR write, no SPR-table check).
    pub mtspr1_stores_to_memory: bool,
    /// Vendor extension instructions that the reference emulator cannot execute (`bn.fl1`, `bt.push/pop`, `bn.msw`,
    /// `bn.mlwz`, `bg.divl*`). Default (false): they stay unmodelled, so differential equality with the reference emulator holds.
    /// The executors check this gate; nine vendor instructions are behind it.
    pub ext_insn: bool,
    /// Bits 9 and 10 of SR read as F and CY, and a write of SR (`mtspr`, `rfe`) sets F and CY, as the vendor simulator
    /// does [C: compared with it]. Default ON. Off gives the reference emulator's reading:
    /// SR is a plain latch that never reads or writes F and CY (needed to compare long runs).
    pub sr_flag_mirror: bool,
}

impl Default for Quirks {
    fn default() -> Self {
        Self {
            bg_bnf_is_vendor: true,
            mul_sets_high: true,
            bg_bf_is_13_bit: false,
            mtspr1_stores_to_memory: false,
            ext_insn: false,
            sr_flag_mirror: true,
        }
    }
}

impl Quirks {
    /// Every switch name accepted by [`Quirks::set`], in field order.
    pub const NAMES: [&'static str; 6] = [
        "bg_bnf_is_vendor",
        "mul_sets_high",
        "bg_bf_is_13_bit",
        "mtspr1_stores_to_memory",
        "ext_insn",
        "sr_flag_mirror",
    ];

    /// The switch called `name` (a field name), or `None` for an unknown name.
    #[must_use]
    pub fn get(&self, name: &str) -> Option<bool> {
        Some(match name {
            "bg_bnf_is_vendor" => self.bg_bnf_is_vendor,
            "mul_sets_high" => self.mul_sets_high,
            "bg_bf_is_13_bit" => self.bg_bf_is_13_bit,
            "mtspr1_stores_to_memory" => self.mtspr1_stores_to_memory,
            "ext_insn" => self.ext_insn,
            "sr_flag_mirror" => self.sr_flag_mirror,
            _ => return None,
        })
    }

    /// Sets the switch called `name`; false (nothing changed) for an unknown name.
    pub fn set(&mut self, name: &str, on: bool) -> bool {
        let slot = match name {
            "bg_bnf_is_vendor" => &mut self.bg_bnf_is_vendor,
            "mul_sets_high" => &mut self.mul_sets_high,
            "bg_bf_is_13_bit" => &mut self.bg_bf_is_13_bit,
            "mtspr1_stores_to_memory" => &mut self.mtspr1_stores_to_memory,
            "ext_insn" => &mut self.ext_insn,
            "sr_flag_mirror" => &mut self.sr_flag_mirror,
            _ => return false,
        };
        *slot = on;
        true
    }
}
