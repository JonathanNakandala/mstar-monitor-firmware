//! The paged window of a `DisplayPort` receiver: one byte address shows a different packet per page, chosen by the low
//! nibble of the select byte (5 VSC, 6 HDR metadata, 9 SPD) [C headline 3].

use super::plan::PagedDef;

/// Packet-absent value of a page with no packet in the row (any non-zero means absent).
pub(super) const ABSENT: u8 = 1;

impl PagedDef {
    /// The page chosen by the select byte's current value.
    #[must_use]
    pub fn page(select_value: u8) -> u8 {
        select_value & 0x0F
    }

    /// True if `addr` is a byte the window answers.
    #[must_use]
    pub fn covers(&self, addr: u32) -> bool {
        addr == self.absent || self.data.contains(&addr)
    }

    /// Origin offset of `addr`: 0 for the absent byte, 1 for a data byte.
    #[must_use]
    pub fn origin_of(&self, addr: u32) -> usize {
        self.origin + usize::from(addr != self.absent)
    }

    /// The byte read at `addr` with `page` selected.
    #[must_use]
    pub fn read(&self, addr: u32, page: u8) -> u8 {
        let packet = self.pages.get(&page);
        if addr == self.absent {
            return if packet.is_some() { 0 } else { ABSENT };
        }
        let index = self.data.iter().position(|a| *a == addr).unwrap_or(usize::MAX);
        packet.and_then(|p| p.get(index)).copied().unwrap_or(0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;

    fn window() -> PagedDef {
        let pages = BTreeMap::from([(6u8, vec![2u8, 1, 0x55])]);
        PagedDef { select: 0x10, absent: 0x20, data: vec![0x30, 0x31, 0x34], pages, origin: 0 }
    }

    #[test]
    fn a_page_with_a_packet_reads_present_and_shows_its_bytes() {
        let w = window();
        assert_eq!(w.read(0x20, 6), 0);
        assert_eq!([w.read(0x30, 6), w.read(0x31, 6), w.read(0x34, 6)], [2, 1, 0x55]);
    }

    #[test]
    fn other_pages_read_absent_with_zero_data() {
        let w = window();
        assert_eq!(w.read(0x20, 0), ABSENT);
        assert_eq!(w.read(0x20, 9), ABSENT);
        assert_eq!(w.read(0x30, 9), 0);
        assert_eq!(PagedDef::page(0xA6), 6);
    }
}
