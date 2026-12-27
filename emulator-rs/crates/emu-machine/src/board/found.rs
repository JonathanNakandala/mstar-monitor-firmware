//! What can be said about an image no profile matches: its size, its container and the chip string of its boot loader.
//! Only the boot area (the first 64 KiB), the table and the descriptor are looked at.

/// What to do about an unknown image (part of the refusal text).
pub(super) const SUGGESTION: &str =
    "Draft a board with `mstarfw board new FILE`, name one with --board, or try --board generic-mstar (guesses only).";

/// The boot loader's chip string is searched this far.
const BOOT_AREA: usize = 0x1_0000;

/// One line: length, partition table and descriptor if any, chip string if any.
pub(super) fn found(image: &[u8]) -> String {
    let structure = match mstar_image::locate(image) {
        Ok(l) => format!(
            "partition table at {:#x} with {} entries, image descriptor at {:#x}",
            l.table_at,
            l.entries.len(),
            l.descriptor_at
        ),
        Err(e) => match mstar_image::find_table(image) {
            Ok(at) => format!("partition table at {at:#x}, but {e}"),
            Err(_) => "no MStar partition table".to_owned(),
        },
    };
    let boot = image.get(..image.len().min(BOOT_AREA)).unwrap_or(image);
    let chip = boot.windows(5).position(|w| w == b"MST9U").map_or_else(
        || "no chip string".to_owned(),
        |at| {
            let name: String = boot
                .iter()
                .skip(at)
                .take(8)
                .take_while(|b| b.is_ascii_alphanumeric())
                .map(|b| char::from(*b))
                .collect();
            format!("chip string {name}")
        },
    );
    format!("{} bytes, {structure}, {chip}", image.len())
}
