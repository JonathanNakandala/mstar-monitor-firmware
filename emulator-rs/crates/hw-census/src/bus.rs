//! One line of the `emu trace --bus` JSON-lines file, parsed without a JSON library.

/// First address of the register window; everything below it is not a register.
pub const REG_BASE: u32 = 0xa000_0000;

/// One bus access.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Access {
    /// Physical address (0xa0.. register window).
    pub address: u32,
    /// Instruction count at the access.
    pub icount: u64,
    /// True for a write.
    pub write: bool,
    /// Access size in bytes (1, 2 or 4).
    pub size: u8,
    /// Value read or written.
    pub value: u32,
}

fn number_after(line: &str, key: &str) -> Option<u64> {
    let start = line.find(key)? + key.len();
    let rest = line.get(start..)?;
    let end = rest.find(|c: char| !c.is_ascii_digit()).unwrap_or(rest.len());
    rest.get(..end)?.parse().ok()
}

/// Parse one trace line; `None` for the end record and anything that is not a bus access.
#[must_use]
pub fn parse_line(line: &str) -> Option<Access> {
    let address = u32::try_from(number_after(line, "\"address\":")?).ok()?;
    let icount = number_after(line, "\"icount\":")?;
    let size = u8::try_from(number_after(line, "\"size\":")?).ok()?;
    let value = u32::try_from(number_after(line, "\"value\":")?).ok()?;
    let write = line.contains("\"kind\":\"w\"");
    Some(Access { address, icount, write, size, value })
}

/// The 512-byte register bank of an address (`0x1130` for the panel transmitter block), `None` outside the window.
#[must_use]
pub fn bank_of(address: u32) -> Option<u32> {
    address.checked_sub(REG_BASE).map(|o| o >> 9)
}

/// The vendor 24-bit handle of a byte address (`bank << 8 | register`, the form the listings use, for example
/// `0x113008`), `None` outside the window or for the upper halves of the 32-bit register cells.
#[must_use]
pub fn handle_of(address: u32) -> Option<u32> {
    let bank = bank_of(address)?;
    let o = address & 0x1ff;
    if o & 2 != 0 {
        return None;
    }
    Some(bank << 8 | ((o >> 2) * 2 + (o & 1)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_a_write_and_skips_the_end_record() {
        let l = r#"{"address":2686459712,"icount":7,"kind":"w","phase":"stage1","seq":1,"size":4,"value":61440}"#;
        let a = parse_line(l).unwrap();
        assert_eq!((a.address, a.icount, a.write, a.size, a.value), (2_686_459_712, 7, true, 4, 61440));
        assert!(parse_line(r#"{"dropped":0,"end":true}"#).is_none());
        assert!(!parse_line(&l.replace("\"w\"", "\"r\"")).unwrap().write);
    }

    #[test]
    fn handle_follows_the_riu_cell_layout() {
        assert_eq!(handle_of(0xa022_6010), Some(0x11_3008));
        assert_eq!(handle_of(0xa022_6011), Some(0x11_3009));
        assert_eq!(handle_of(0xa022_6000), Some(0x11_3000));
        assert_eq!(handle_of(0xa022_6012), None);
        assert_eq!(handle_of(0x9000_0000), None);
        assert_eq!(bank_of(0xa022_6010), Some(0x1130));
    }
}
