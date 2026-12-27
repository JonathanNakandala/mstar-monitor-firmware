//! The profiles and register tables built into the binary (data files under `emulator-rs/data/boards`).

use super::Board;
use super::detect::{Decision, detect};
use emu_core::{EmuError, EmuResult};

/// Id of the Dell UP2718Q profile, the default of every API that takes no board.
pub const DELL_ID: &str = "dell-up2718q";
/// Id of the opt-in profile for unknown boards: chip guesses only, never chosen by detection.
pub const GENERIC_ID: &str = "generic-mstar";

/// `(id, profile text)`. A profile may `extends` another one in this list.
const BOARDS: &[(&str, &str)] = &[
    (DELL_ID, include_str!("../../../../data/boards/dell-up2718q.json")),
    ("dell-up2718q-update", include_str!("../../../../data/boards/dell-up2718q-update.json")),
    ("lg-28mq780", include_str!("../../../../data/boards/lg-28mq780.json")),
    ("lg-27gp950", include_str!("../../../../data/boards/lg-27gp950.json")),
    ("samsung-odyssey-g5", include_str!("../../../../data/boards/samsung-odyssey-g5.json")),
    ("dough-spectrum-one", include_str!("../../../../data/boards/dough-spectrum-one.json")),
    ("hp-u28", include_str!("../../../../data/boards/hp-u28.json")),
    ("lg-27gl850", include_str!("../../../../data/boards/lg-27gl850.json")),
    ("ktc-m27p20p", include_str!("../../../../data/boards/ktc-m27p20p.json")),
    ("cooler-master-gp27u", include_str!("../../../../data/boards/cooler-master-gp27u.json")),
    ("bare-aeon", include_str!("../../../../data/boards/bare-aeon.json")),
    ("aeon-r2-generic", include_str!("../../../../data/boards/aeon-r2-generic.json")),
    ("dell-up3218k", include_str!("../../../../data/boards/dell-up3218k.json")),
    ("dell-up3218k-m2t102", include_str!("../../../../data/boards/dell-up3218k-m2t102.json")),
    ("dell-s718ql", include_str!("../../../../data/boards/dell-s718ql.json")),
    (GENERIC_ID, include_str!("../../../../data/boards/generic-mstar.json")),
];

/// `(path as written in a profile's `registers.table` / `registers.extra`, table text)`. The Dell table stays the
/// repository file `emulator-rs/data/boards/dell-up2718q/registers.json`.
const TABLES: &[(&str, &str)] = &[
    (
        "registers/generic-mstar.registers.json",
        include_str!("../../../../data/boards/registers/generic-mstar.registers.json"),
    ),
    (
        "registers/dell-s718ql.registers.json",
        include_str!("../../../../data/boards/registers/dell-s718ql.registers.json"),
    ),
    (
        "registers/lg-27gl850.registers.json",
        include_str!("../../../../data/boards/registers/lg-27gl850.registers.json"),
    ),
    (
        "registers/lg-27gl850.start.registers.json",
        include_str!("../../../../data/boards/registers/lg-27gl850.start.registers.json"),
    ),
    (
        "registers/ktc-m27p20p.registers.json",
        include_str!("../../../../data/boards/registers/ktc-m27p20p.registers.json"),
    ),
    (
        "registers/ktc-m27p20p.source_plugged.registers.json",
        include_str!("../../../../data/boards/registers/ktc-m27p20p.source_plugged.registers.json"),
    ),
    (
        "registers/ktc-m27p20p.dp_rx0.registers.json",
        include_str!("../../../../data/boards/registers/ktc-m27p20p.dp_rx0.registers.json"),
    ),
    (
        "registers/ktc-m27p20p.hdmi_rx23.registers.json",
        include_str!("../../../../data/boards/registers/ktc-m27p20p.hdmi_rx23.registers.json"),
    ),
    (
        "registers/cooler-master-gp27u.registers.json",
        include_str!("../../../../data/boards/registers/cooler-master-gp27u.registers.json"),
    ),
    (
        "registers/cooler-master-gp27u.source_plugged.registers.json",
        include_str!("../../../../data/boards/registers/cooler-master-gp27u.source_plugged.registers.json"),
    ),
    (
        "registers/lg-28mq780.registers.json",
        include_str!("../../../../data/boards/registers/lg-28mq780.registers.json"),
    ),
    (
        "registers/lg-28mq780.r2_ready.registers.json",
        include_str!("../../../../data/boards/registers/lg-28mq780.r2_ready.registers.json"),
    ),
    (
        "registers/lg-27gp950.registers.json",
        include_str!("../../../../data/boards/registers/lg-27gp950.registers.json"),
    ),
    (
        "registers/samsung-odyssey-g5.registers.json",
        include_str!("../../../../data/boards/registers/samsung-odyssey-g5.registers.json"),
    ),
    (
        "registers/dough-spectrum-one.registers.json",
        include_str!("../../../../data/boards/registers/dough-spectrum-one.registers.json"),
    ),
    ("registers/hp-u28.registers.json", include_str!("../../../../data/boards/registers/hp-u28.registers.json")),
    ("registers/bare-aeon.registers.json", include_str!("../../../../data/boards/registers/bare-aeon.registers.json")),
    (
        "registers/dell-up2718q.input_select.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.input_select.registers.json"),
    ),
    (
        "registers/dell-up2718q.menu_walk.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.menu_walk.registers.json"),
    ),
    (
        "registers/dell-up2718q.pbp.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.pbp.registers.json"),
    ),
    (
        "registers/dell-up2718q.pbp_swap.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.pbp_swap.registers.json"),
    ),
    (
        "registers/dell-up2718q.assumed.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.assumed.registers.json"),
    ),
    (
        "registers/dell-up2718q.sweep.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.sweep.registers.json"),
    ),
    (
        "registers/dell-up2718q.factory.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.factory.registers.json"),
    ),
    (
        "registers/dell-up2718q.gradient.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.gradient.registers.json"),
    ),
    (
        "registers/dell-up2718q.dp_rx0.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.dp_rx0.registers.json"),
    ),
    (
        "registers/dell-up2718q.tile.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.tile.registers.json"),
    ),
    (
        "registers/dell-up2718q.hdmi_lock.registers.json",
        include_str!("../../../../data/boards/registers/dell-up2718q.hdmi_lock.registers.json"),
    ),
    (
        "registers/dell-up3218k.registers.json",
        include_str!("../../../../data/boards/registers/dell-up3218k.registers.json"),
    ),
];

/// The ids of the embedded profiles.
#[must_use]
pub fn embedded_ids() -> Vec<&'static str> {
    BOARDS.iter().map(|b| b.0).collect()
}

/// An embedded profile by id.
///
/// # Errors
/// `InvalidArgument` for an unknown id (the message lists the known ones) or a profile that fails to parse.
pub fn embedded(id: &str) -> EmuResult<Board> {
    let text = embedded_text(id).ok_or_else(|| {
        EmuError::InvalidArgument(format!("unknown board {id:?}; known: {}", embedded_ids().join(", ")))
    })?;
    Board::parse(text)
}

/// The JSON text of an embedded profile (also the base of an `extends`).
pub(crate) fn embedded_text(id: &str) -> Option<&'static str> {
    BOARDS.iter().find(|b| b.0 == id).map(|b| b.1)
}

/// The text of an embedded register table by the path a profile writes.
pub(crate) fn table_text(path: &str) -> Option<&'static str> {
    TABLES.iter().find(|t| t.0 == path).map(|t| t.1)
}

impl Board {
    /// Picks the profile among the embedded ones by the image's identity checks.
    ///
    /// # Errors
    /// `InvalidArgument` if an embedded profile does not parse.
    pub fn detect_embedded(image: &[u8]) -> EmuResult<Decision> {
        let boards = embedded_ids().into_iter().map(embedded).collect::<EmuResult<Vec<_>>>()?;
        Ok(detect(image, &boards))
    }
}
