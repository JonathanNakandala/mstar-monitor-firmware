//! Values that depend on the image and not on the board: the profile as it applies to one flash image.
//!
//! `boot.app_entry_from_prefix` names the prefix address of the jump into the application startup (Dell layout: the
//! `bg.j` at 0x2001c4). The application moves in every build, the prefix code does not, so the milestone is read from
//! the image: decode the jump, use its target. A generic (`guess`) profile also takes the table and descriptor places
//! from the image.

use super::{Board, Status};
use emu_aeon_decode::{BranchInsn, Insn, decode};
use emu_core::{Addr, EmuResult};

/// Base address the prefix is loaded at (stage 2 copies it from the descriptor's prefix flash offset).
const PREFIX_BASE: u32 = 0x0020_0000;
const PREFIX_LEN: u32 = 0x3800;

impl Board {
    /// The profile as it applies to `image` (a flash image of the profile's board, padded or not): the application
    /// milestone is read from the prefix jump when the profile asks for it.
    ///
    /// # Errors
    /// `InvalidArgument` if two builds match the image or an overlay does not validate.
    pub fn for_image(&self, image: &[u8]) -> EmuResult<Self> {
        let mut out = match self.build_of(image)? {
            Some(build) => self.with_build(build)?,
            None => self.clone(),
        };
        // A generic profile cannot know where the structures are: take the image's own, when it has them, so that the
        // withheld partitions and the application entry come from this image's table and descriptor.
        if out.status("identify") == Some(Status::Guess)
            && let Ok(l) = mstar_image::locate(image)
        {
            out.identify.descriptor_offset = u32::try_from(l.descriptor_at).unwrap_or(out.identify.descriptor_offset);
            out.identify.partition_table_offset =
                u32::try_from(l.table_at).unwrap_or(out.identify.partition_table_offset);
        }
        if let Some(target) = out.boot.app_entry_from_prefix.and_then(|at| out.prefix_jump_target(image, at)) {
            out.boot.app_entry = Some(target);
        }
        Ok(out)
    }

    /// The target of the `j` at prefix address `at` (`None`: no such jump in this image).
    #[must_use]
    pub fn prefix_jump_target(&self, image: &[u8], at: u32) -> Option<u32> {
        let off = at.checked_sub(PREFIX_BASE).filter(|o| *o < PREFIX_LEN)?;
        let desc = self.identify.descriptor_offset as usize;
        let prefix = u32::from_le_bytes(image.get(desc..desc + 4)?.try_into().ok()?) as usize;
        let start = prefix.checked_add(off as usize)?;
        let bytes = image.get(start..start.checked_add(4)?)?;
        match decode(Addr::new(at), bytes).ok()? {
            (Insn::Branch(BranchInsn::Jump { link: false, target, .. }), _) => Some(target),
            _ => None,
        }
    }
}
