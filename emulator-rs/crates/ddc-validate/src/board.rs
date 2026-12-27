//! What is known about the monitor being checked. Nothing is carried over from one monitor to another: a board without
//! an entry gets the general rules, and [`Rules::describe`] says so in the output.

use crate::cli::{nearest, number};
use crate::vendor::Family;
use emu_machine::{Board, DdcMap, embedded};
use serde_json::Value;

const DATA: &str = include_str!("../data/boards.json");

/// The rules for one run: the general ones, plus what is recorded for the board.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Rules {
    /// The board asked for or recognised.
    pub board: Option<String>,
    /// Its display name, if there is an entry for it.
    pub name: Option<String>,
    /// How the maker's own messages are read.
    pub family: Family,
    /// Bytes of the receive buffer, if known.
    pub buffer: Option<usize>,
    /// Instruction budget of the boot, if the board needs more than the usual one.
    pub limit: Option<u64>,
    /// Whether the model of the second processor takes part.
    pub pm_peer: bool,
    /// Milliseconds to run after the start, for a firmware that is not ready for a second message before.
    pub settle: Option<u32>,
    /// In the emulator this firmware restarts itself after its first message, so checks that send several say nothing.
    pub one_message: bool,
    /// The byte in which the firmware notes which port asked.
    pub port_var: Option<u32>,
    /// The receiver drops messages of a wrong length before the program that `ddc-conform` hands them to.
    pub length_checks_unfair: bool,
}

impl Default for Rules {
    fn default() -> Self {
        Self {
            board: None,
            name: None,
            family: Family::Standard,
            buffer: None,
            limit: None,
            pm_peer: true,
            settle: None,
            one_message: false,
            port_var: None,
            length_checks_unfair: false,
        }
    }
}

fn boards() -> Result<serde_json::Map<String, Value>, String> {
    let doc: Value = serde_json::from_str(DATA).map_err(|e| format!("boards.json: {e}"))?;
    doc.get("boards").and_then(Value::as_object).cloned().ok_or_else(|| "boards.json: no boards".into())
}

fn entry(board: Option<String>, key: &str, value: &Value) -> Result<Rules, String> {
    let bad = |what: &str| format!("boards.json: {key}: {what}");
    let mut rules = Rules { board, ..Rules::default() };
    for (name, v) in value.as_object().ok_or_else(|| bad("not an object"))? {
        match (name.as_str(), v) {
            ("family", Value::String(s)) => rules.family = Family::parse(s).ok_or_else(|| bad("family"))?,
            ("length_checks_unfair", Value::Bool(b)) => rules.length_checks_unfair = *b,
            ("pm_peer", Value::Bool(b)) => rules.pm_peer = *b,
            ("one_message", Value::Bool(b)) => rules.one_message = *b,
            ("settle", Value::Number(n)) => rules.settle = n.as_u64().and_then(|n| u32::try_from(n).ok()),
            ("limit", Value::Number(n)) => rules.limit = n.as_u64(),
            ("port_var", Value::String(s)) => rules.port_var = u32::try_from(number(s)?).ok(),
            _ => return Err(bad(name)),
        }
    }
    Ok(rules)
}

impl Rules {
    /// The rules for a board id. An id without an entry gets the general rules.
    ///
    /// # Errors
    /// The data built into the program is malformed.
    pub fn for_id(id: &str) -> Result<Self, String> {
        match embedded(id) {
            Ok(board) if boards()?.contains_key(id) => Self::for_board(&board),
            _ => Ok(Self { board: Some(id.to_owned()), ..Self::default() }),
        }
    }

    /// The rules for a loaded board (and its build, if that was recognised).
    ///
    /// # Errors
    /// As [`Rules::for_id`], or a map in the board's folder that cannot be read.
    pub fn for_board(board: &Board) -> Result<Self, String> {
        let known = boards()?;
        let build = board.build_id.as_ref().map(|b| format!("{}@{b}", board.id));
        // A folder may use any id, also one of a built-in board: its own files are what counts.
        let found = build
            .iter()
            .chain([&board.id])
            .filter(|_| !board.in_folder())
            .find_map(|k| known.get(k).map(|v| (k.as_str(), v)));
        let mut rules = match found {
            Some((key, value)) => Self { name: Some(board.name.clone()), ..entry(Some(board.id.clone()), key, value)? },
            None => Self { board: Some(board.id.clone()), ..Self::default() },
        };
        let map = DdcMap::for_board(board).map_err(|e| e.to_string())?;
        rules.buffer = map.map(|m| m.buffer_size as usize).filter(|n| *n > 0);
        Ok(rules)
    }

    /// One sentence for the output: which rules were used.
    #[must_use]
    pub fn describe(&self) -> String {
        let maker = match self.family {
            Family::Standard => "Its maker's own messages are not known here",
            Family::Dell | Family::Mstar => "Its maker's own messages are known in part",
        };
        match (&self.board, &self.name) {
            (_, Some(name)) => format!("the general rules, and what is recorded for: {name}. {maker}."),
            (Some(id), None) => {
                let ids = boards().unwrap_or_default();
                let hint = nearest(id, ids.keys().map(String::as_str).filter(|k| !k.contains('@')))
                    .filter(|k| k != id)
                    .map(|k| format!(" Did you mean {k}?"))
                    .unwrap_or_default();
                format!("the general rules only: nothing is recorded for {id:?}.{hint}")
            }
            (None, None) if self.family != Family::Standard => {
                format!("the general rules, and the {:?} messages (--family)", self.family)
            }
            (None, None) => "the general rules only: no monitor was named (--board)".into(),
        }
    }
}

/// The ids with an entry, for the help text.
#[must_use]
pub fn known_ids() -> Vec<String> {
    boards().unwrap_or_default().keys().filter(|k| !k.contains('@')).cloned().collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_entry_is_read_and_names_a_board() {
        for (key, value) in &boards().unwrap() {
            entry(None, key, value).unwrap();
            let id = key.split('@').next().unwrap();
            assert_eq!(embedded(id).unwrap().id, id);
        }
        assert!(entry(None, "x", &serde_json::json!({"limmit": 1})).is_err());
    }

    #[test]
    fn a_board_without_an_entry_gets_the_general_rules_and_says_so() {
        let r = Rules::for_id("acme-x1").unwrap();
        assert_eq!(Rules { board: None, ..r.clone() }, Rules::default());
        assert!(r.describe().contains("general rules only: nothing is recorded for \"acme-x1\""));
        assert!(Rules::for_id("dell-up2718").unwrap().describe().contains("Did you mean dell-up2718q?"));
        assert!(Rules::default().describe().contains("no monitor was named"));
    }

    #[test]
    fn the_dells_values_stay_with_the_dell() {
        let dell = Rules::for_id("dell-up2718q").unwrap();
        assert_eq!((dell.family, dell.buffer, dell.length_checks_unfair), (Family::Dell, Some(0x40), true));
        let ktc = Rules::for_id("ktc-m27p20p").unwrap();
        assert_eq!((ktc.family, ktc.buffer, ktc.length_checks_unfair), (Family::Mstar, Some(0x80), false));
        assert_eq!((ktc.pm_peer, ktc.limit), (false, Some(2_000_000_000)));
        let mut dough = embedded("dough-spectrum-one").unwrap();
        let mut of = |build: &str| {
            dough.build_id = Some(build.into());
            let r = Rules::for_board(&dough).unwrap();
            (r.one_message, r.settle)
        };
        assert_eq!((of("es07d03-108"), of("es07d03-Beta-03")), ((true, None), (false, Some(5000))));
        assert_eq!(Rules::for_id("dell-up3218k").unwrap().family, Family::Standard);
    }

    #[test]
    fn a_build_can_have_its_own_entry() {
        let mut g5 = embedded("samsung-odyssey-g5").unwrap();
        g5.build_id = Some("1005.3".into());
        assert_eq!(Rules::for_board(&g5).unwrap().port_var, None);
        g5.build_id = Some("1012.1".into());
        assert_eq!(Rules::for_board(&g5).unwrap().port_var, Some(0x4c_4ce8));
    }
}
