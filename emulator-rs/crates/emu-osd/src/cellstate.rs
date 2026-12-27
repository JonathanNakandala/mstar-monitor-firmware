//! Boards whose menu picture comes from the scaler OSD engine alone ([`crate::cell`]) and that have no OSD map: the Dough
//! Spectrum One. All a front end needs besides the stores is where the UI state byte is, per build.

use serde_json::Value;

const DOUGH: &str = include_str!("../../../data/osd/dough-spectrum-one.cellstate.json");

/// What a front end knows about such a build.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CellState {
    /// UI state byte; `None` for a build the table does not list.
    pub ui_state: Option<u32>,
    /// UI state value with no menu open.
    pub idle_ui: u32,
    /// UI state value after the menu timed out.
    pub timeout_ui: Option<u32>,
}

/// The entry of `board` (and `build`), if the board is of this kind.
#[must_use]
pub fn cell_state(board: &str, build: Option<&str>) -> Option<CellState> {
    let v: Value = serde_json::from_str(DOUGH).ok()?;
    if v.get("board")?.as_str()? != board {
        return None;
    }
    let ui_state = build
        .and_then(|b| v.get("builds")?.get(b)?.as_str())
        .and_then(|s| u32::from_str_radix(s.strip_prefix("0x")?, 16).ok());
    let idle_ui = u32::try_from(v.get("idle_ui")?.as_u64()?).ok()?;
    let timeout_ui = v.get("timeout_ui").and_then(Value::as_u64).and_then(|n| u32::try_from(n).ok());
    Some(CellState { ui_state, idle_ui, timeout_ui })
}

#[cfg(test)]
mod tests {
    use super::cell_state;

    #[test]
    fn dough_builds_have_a_state_byte_and_other_boards_none() {
        let s = cell_state("dough-spectrum-one", Some("es07d03-107")).unwrap();
        assert_eq!((s.ui_state, s.idle_ui), (Some(0x45_282c), 6));
        assert_eq!(s.timeout_ui, Some(4));
        assert_eq!(cell_state("dough-spectrum-one", None).unwrap().ui_state, None);
        assert!(cell_state("ktc-m27p20p", None).is_none());
    }
}
