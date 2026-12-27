//! Withheld ranges taken from the image's own partition table (`dma.withheld_partitions`).
//!
//! Boards whose Secure R2 partition moves from build to build (the Dough builds put it at a different flash offset in
//! each) name the partition ids instead of a fixed range; the ranges come from the table at
//! `identify.partition_table_offset`: magic (8 bytes), entry count (big-endian 16 bit at +12), entries of 11 bytes from
//! +14: id (u16), address (u32), length (u32), flags (u8), all big-endian. Only the place is read, never the content.

use super::Board;
use emu_core::{EmuError, EmuResult};

impl Board {
    /// The flash ranges a flash-to-DRAM copy sees as zeros: `dma.withheld` plus the ranges of the partitions named in
    /// `dma.withheld_partitions` found in `image`'s partition table, sorted and merged.
    ///
    /// # Errors
    /// `InvalidImage` if partitions are named but the table is not where the profile says.
    pub fn withheld_ranges(&self, image: &[u8]) -> EmuResult<Vec<(u32, u32)>> {
        let mut out = self.dma.withheld.clone();
        if !self.dma.withheld_partitions.is_empty() {
            let at = self.identify.partition_table_offset as usize;
            let Some(entries) = mstar_image::entries_lenient(image, at) else {
                return Err(EmuError::InvalidImage(format!(
                    "board {}: no partition table at {at:#x}, cannot place the withheld partitions",
                    self.id
                )));
            };
            for e in entries {
                if self.dma.withheld_partitions.contains(&e.ident) && e.length > 0 {
                    out.push((e.address, e.address.saturating_add(e.length)));
                }
            }
        }
        out.sort_unstable();
        let mut merged: Vec<(u32, u32)> = Vec::new();
        for r in out {
            match merged.last_mut() {
                Some(last) if r.0 <= last.1 => last.1 = last.1.max(r.1),
                _ => merged.push(r),
            }
        }
        Ok(merged)
    }
}
