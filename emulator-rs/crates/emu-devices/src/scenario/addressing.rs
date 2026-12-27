//! Register handles and the per-receiver offset functions of the spec (`addressing` section).

/// First byte of the RIU register space.
pub const RIU_BASE: u32 = 0xA000_0000;

/// The RIU byte of an 8-bit register handle: `0xA0000000 + 2h - (h & 1)` [C, spec `addressing.handle_to_byte`]. Consecutive
/// handles are therefore pairs of bytes: handles 0x173080, 0x173081, 0x173082 are bytes ...6100, ...6101, ...6104.
#[must_use]
pub fn handle_byte(handle: u32) -> u32 {
    RIU_BASE.wrapping_add(handle.wrapping_mul(2)).wrapping_sub(handle & 1)
}

/// True if a spec `handle` field is already an absolute RIU byte (the power-management pins `0xA0000904` ...).
#[must_use]
pub fn is_absolute(handle: u32) -> bool {
    handle >= RIU_BASE
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn handles_pair_up_into_bytes() {
        assert_eq!(handle_byte(0x17_3002), 0xA02E_6004);
        assert_eq!(handle_byte(0x17_3003), 0xA02E_6005);
        assert_eq!(handle_byte(0x17_3080), 0xA02E_6100);
        assert_eq!(handle_byte(0x17_3082), 0xA02E_6104);
        assert_eq!(handle_byte(0x17_0383), 0xA02E_0705);
    }

    #[test]
    fn absolute_handles_are_recognised() {
        assert!(is_absolute(0xA000_0904));
        assert!(!is_absolute(0x17_3002));
    }
}
