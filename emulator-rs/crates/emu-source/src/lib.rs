//! Plugged-in video sources for the emulator.
//!
//! The crate describes what is connected to a monitor's input ports and when it changes: ports, devices, the signal
//! state of a source (timing, pixel format, depth, colorimetry, HDR, VRR, audio, scrambling and a `protected` flag), an
//! `emu.source/1` file with a timeline, a per-board map (`emu.source-map/1`) and a synthetic EDID builder. It has no CPU,
//! board, register-file or transport types: it only turns a description into neutral rows and event names that the
//! emulator machine applies through the machinery it already has (`SignalOverlay`, `emu.events/1`).
//!
//! The `protected` flag is serialised and displayed only. It is never lowered to a register row (a lint test checks
//! it). DDC/CI messages in a file are refused when they can write unless the file sets `allow_writes`; nothing in the
//! crate talks to a device. EDID presets are synthetic: built from the public standards, never copied from a monitor.
//! Evidence grades as elsewhere: [C] confirmed, [I] inferred, [U] unknown.

mod action_parse;
mod ddc_class;
mod dp;
mod drm_rows;
mod edid;
mod edid_info;
mod error;
mod file;
mod hdmi;
mod hdmi_pkt;
mod json;
mod lower;
mod lower_rows;
mod map;
mod signal;
mod signal_parse;
mod timeline;
mod timing;
mod timing_table;
mod vsc_rows;

pub use ddc_class::{DdcClass, DdcKind, classify, family_of};
pub use dp::{
    DP_RX1_CAPTURE, DpLink, DpRate, Row, Tag, dp_rows, dp_rows_on, firmware_pixel_clock_10khz, firmware_refresh_hz,
};
pub use drm_rows::{dp_drm_rows, drm_frame, hdmi_drm_rows};
pub use edid::{EdidSpec, block_checksum_ok, build_edid, preset, preset_names, summarize};
pub use edid_info::{EdidInfo, inspect};
pub use error::{Result, SourceError};
pub use file::{Device, Link, SOURCE_SCHEMA, SourceFile};
pub use hdmi::{HdmiRows, arm_rows, gcp_depth_address, h_period, hdmi_rows, latch_rows, tmds, window_byte};
pub use hdmi_pkt::{
    AviParams, DrmParams, InfoFrame, audio_if, avi, cd_of_depth, depth_of_cd, drm, gcp, gcp_window, spd, vrr_spd,
};
pub use lower::{EventPost, Lowered, lower_events, rows_at, silent_entries};
pub use map::{PortClass, PortMap, SOURCE_MAP_SCHEMA, SourceMap, Status, embedded_map, embedded_map_ids};
pub use signal::{Audio, AudioKind, Colorimetry, Format, Hdr, Range, SignalState, Vrr, VrrKind};
pub use timeline::{Action, Clock, Entry, PortState, Timeline, is_read_message};
pub use timing::Timing;
pub use timing_table::{cta_vics, dmt_ids};
