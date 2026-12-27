//! Which boards the window can show, and how: the Dell UP2718Q (draw-primitive OSD), the two Dell UP3218K builds
//! (the same OSD code family, maps found by structural match), the second rule family (KTC M27P20P, Cooler Master GP27U:
//! cells in the scaler OSD engine), the Dough Spectrum One (the same engine, no map), and the Samsung G5 (draw-primitive hooks, a plane per page). One table decides the picker's `runnable` flag, the one-line label of what is supported, the OSD map and the part of the
//! canvas the window shows. A board with no row stays greyed with the reason "no OSD map".

use crate::frame::View;
use emu_machine::Board;
use emu_osd::OsdMap;
use emu_osd::cellstate::cell_state;

/// How the picture of a board is made.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    /// Draw-primitive hooks and the board's own bitmaps and strings: the Dell UP2718Q.
    Dell,
    /// The same hooks on a UP3218K build (partitions 0811 and 0821).
    Up3218k,
    /// The firmware's stores into the scaler OSD engine: KTC and GP27U (`emu_osd::cell`).
    Cell,
    /// Draw-primitive hooks, one plane per page: the Samsung G5 (partitions 0816, 0826 and its own fonts).
    Samsung,
}

/// What the window knows about one board.
#[derive(Clone, Debug)]
pub struct Support {
    /// The picture family.
    pub kind: Kind,
    /// The embedded OSD map; `None` for a board with a state-byte table only ([`emu_osd::cellstate`]).
    pub map: Option<OsdMap>,
    /// UI state byte.
    pub ui_state: Option<u32>,
    /// UI states of the closed OSD.
    pub idle_ui: Vec<u32>,
    /// The part of the canvas that is shown.
    pub view: View,
    /// A short label of what the picture contains, for the picker.
    pub label: &'static str,
    /// The event that gives the board a source at load.
    pub startup: &'static str,
    /// Ticks to run after it before the first key, at least.
    pub min_settle: u32,
}

/// The Dell's start-up plug.
const PLUG: &str = "source_plug_dp1";

/// The menu block of a UP3218K canvas: with the standby CPU's orientation byte at its landscape value the firmware's own
/// arithmetic puts the menu at (2388, 1476), 1330 wide, and the shortcut tiles at x 3275 to 3770, y 2093 to the bottom edge [I, seen
/// on both builds]; a crop that holds both and the quick panels.
const UP3218K_VIEW: [usize; 4] = [2300, 1400, 1500, 760];

/// The part of the engine's canvas (KTC 2400 x 1350, GP27U 2560 x 1440) that holds the centred popups and the menu at the
/// bottom right.
const KTC_VIEW: [usize; 4] = [900, 450, 1500, 900];
const GP27U_VIEW: [usize; 4] = [960, 480, 1600, 920];

/// The Samsung's plane frame: the joystick guide, the menu and the source list fit; the panel position is not modelled.
const SAMSUNG_VIEW: [usize; 4] = [0, 0, 800, 600];

/// The Samsung G5 row of one build: its keys are ignored for about 115,000 ticks without a source, and the menu walks
/// pressed the first key about 29,000 ticks after it.
fn samsung(build: &str) -> Option<Support> {
    let map = OsdMap::embedded_samsung(build)?;
    let view = View { crop: SAMSUNG_VIEW, ..View::DELL_MENU };
    let label = "OSD with text and icons, screen position not modelled";
    let (ui_state, idle_ui) = (map.ui_state, map.idle_ui.clone());
    let (kind, startup, min_settle) = (Kind::Samsung, "source_present", 28_000);
    Some(Support { kind, map: Some(map), ui_state, idle_ui, view, label, startup, min_settle })
}

/// The middle of the Dough's 2560 x 1440 engine canvas, where its menu (742 x 408) opens by default [C run].
const DOUGH_VIEW: [usize; 4] = [640, 360, 1280, 720];

/// A board drawn from the engine stores alone: no map, a start-up of key events (the profile's `osd_start` quirk).
fn cell_only(board: &str, build: Option<&str>) -> Option<Support> {
    let s = cell_state(board, build)?;
    let view = View { crop: DOUGH_VIEW, ..View::DELL_MENU };
    let label = "OSD via layout quirk, colour order inferred";
    let (kind, startup, min_settle) = (Kind::Cell, "key_release_all", 0);
    let (ui_state, idle_ui) = (s.ui_state, vec![s.idle_ui]);
    Some(Support { kind, map: None, ui_state, idle_ui, view, label, startup, min_settle })
}

/// The support row of `board` when the image is build `build` of it (only the Samsung's rows differ by build).
#[must_use]
pub fn support_for(board: &str, build: Option<&str>) -> Option<Support> {
    match board {
        "samsung-odyssey-g5" => build.and_then(samsung),
        _ => cell_only(board, build).or_else(|| support(board)),
    }
}

/// The support row of a loaded board: for one from a folder, made from its own menu map. The whole canvas is shown, as nobody
/// has said where the menu sits.
///
/// # Errors
/// The folder's menu map cannot be read or parsed.
pub fn support_of(board: &Board, build: Option<&str>) -> Result<Option<Support>, String> {
    if !board.in_folder() {
        return Ok(support_for(&board.id, build));
    }
    let Some(map) = crate::side::osd_map(board)? else { return Ok(None) };
    let (width, height) = (map.canvas.0 as usize, map.canvas.1 as usize);
    let kind = if map.gop.is_some() { Kind::Cell } else { Kind::Dell };
    let (ui_state, idle_ui) = (map.ui_state, map.idle_ui.clone());
    let view = View { crop: [0, 0, width, height], ..View::DELL_MENU };
    let label = "OSD from the board's own folder";
    Ok(Some(Support { kind, map: Some(map), ui_state, idle_ui, view, label, startup: PLUG, min_settle: 0 }))
}

/// The support row of `board`, if the window can show it (the Samsung's: of its older build, for the picker).
#[must_use]
pub fn support(board: &str) -> Option<Support> {
    let with = |crop| View { crop, ..View::DELL_MENU };
    let row = |kind, map: OsdMap, view, label| {
        let (ui_state, idle_ui) = (map.ui_state, map.idle_ui.clone());
        Support { kind, map: Some(map), ui_state, idle_ui, view, label, startup: PLUG, min_settle: 0 }
    };
    if board == "samsung-odyssey-g5" {
        return samsung("1005.3");
    }
    if let Some(map) = OsdMap::for_board(board) {
        return Some(row(Kind::Dell, map, View::DELL_MENU, "full OSD with icons"));
    }
    if let Some(map) = OsdMap::embedded_up3218k(board) {
        return Some(row(Kind::Up3218k, map, with(UP3218K_VIEW), "OSD with icons"));
    }
    let Some(map) = OsdMap::embedded_gop(board) else { return cell_only(board, None) };
    let crop = if board == "ktc-m27p20p" { KTC_VIEW } else { GP27U_VIEW };
    Some(row(Kind::Cell, map, with(crop), "OSD with icons, colour order inferred"))
}
