//! Power loss part-way through a write (boot tests of a half-written flash). The unit is a cell: one byte erased or one
//! byte of page data taken in. The operation that runs out keeps its first cells and nothing after it changes the chip.
//! A real interrupted erase or program leaves cells undefined; the ordered prefix is a model choice [I].

/// The supply of the chip.
#[derive(Clone, Copy, Debug, Default)]
pub(super) struct Power {
    left: Option<u64>,
    lost: bool,
}

impl Power {
    pub(super) fn cut_after(&mut self, cells: u64) {
        *self = Self { left: Some(cells), lost: false };
    }

    pub(super) fn lost(self) -> bool {
        self.lost
    }

    /// How many of `want` cells still happen; fewer than asked means the power went in this operation.
    pub(super) fn grant(&mut self, want: u32) -> u32 {
        let Some(left) = self.left else { return want };
        let granted = left.min(u64::from(want)) as u32;
        self.left = Some(left - u64::from(granted));
        self.lost |= granted < want;
        granted
    }
}

#[cfg(test)]
mod tests {
    use super::super::{Outcome, SpiNor};

    fn sector_write(cells: u64) -> SpiNor {
        let mut c = SpiNor::new(&[0x0F; 0x2000], Vec::new());
        c.cut_power_after(cells);
        c.transaction(&[0x06], 0);
        c.transaction(&[0x20, 0, 0, 0], 0);
        c.transaction(&[0x06], 0);
        c.transaction(&[0x02, 0, 0, 0, 0x11, 0x22, 0x33], 0);
        c
    }

    #[test]
    fn an_erase_cut_short_keeps_the_rest_of_the_old_sector() {
        let c = sector_write(0x10);
        assert_eq!(c.bytes(0x0F, 2), Some(&[0xFF, 0x0F][..]));
        assert!(c.power_lost());
        assert_eq!(c.log.iter().map(|e| e.outcome).collect::<Vec<_>>(), [Outcome::PowerLost; 2]);
    }

    #[test]
    fn a_program_cut_short_leaves_the_tail_erased_and_later_commands_change_nothing() {
        let mut c = sector_write(0x1002);
        assert_eq!(c.bytes(0, 4), Some(&[0x11, 0x22, 0xFF, 0xFF][..]));
        c.transaction(&[0x06], 0);
        c.transaction(&[0x20, 0, 0x10, 0], 0);
        assert_eq!((c.bytes(0x1000, 1), c.power_lost()), (Some(&[0x0F][..]), true));
    }

    #[test]
    fn enough_cells_means_no_loss() {
        let c = sector_write(0x1003);
        assert_eq!((c.bytes(0, 3), c.power_lost()), (Some(&[0x11, 0x22, 0x33][..]), false));
    }
}
