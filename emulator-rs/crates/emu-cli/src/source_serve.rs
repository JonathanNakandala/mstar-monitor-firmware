//! Serving an EDID to a host through the emulator's own models (S5). The code is `emu_session::edid` (the `emu serve` ops
//! `host_read` and `edid_change` run the same models); this is the `anyhow` face of it for `emu source` and `emu run --source`.

use crate::errors::usage;

pub use emu_session::edid::model_of;

/// The bytes of `blocks` of `edid` as a host reads them from `port` (`DisplayPort`: the SRAM window; HDMI: the EEPROM part).
///
/// # Errors
/// A block the EDID does not have, or (HDMI) beyond the 256 byte part.
pub fn serve(port: &str, edid: &[u8], blocks: &[u8]) -> anyhow::Result<Vec<u8>> {
    emu_session::edid::serve(port, edid, blocks).map_err(usage)
}
