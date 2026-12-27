//! A firmware file in the offline emulator, with the settings of its board. Used by `ddc-conform` and `ddc-probe`. A board
//! without a map is refused: with another monitor's addresses the run would only end in nonsense.

use crate::board::Rules;
use emu_machine::{BOOT_LIMIT, Board, DdcMap, Decision, Machine, embedded};

/// What the user may set by hand; everything else comes from the board.
#[derive(Clone, Debug, Default)]
pub struct Overrides {
    /// A board id, folder or file in place of recognising the image.
    pub board: Option<String>,
    /// A map file in place of the board's.
    pub map: Option<String>,
    /// Instruction budget of the boot.
    pub limit: Option<u64>,
    /// `--no-pm-peer yes|no`.
    pub no_pm_peer: Option<bool>,
}

/// A booted machine and what belongs to it.
pub struct Firmware {
    /// The machine, at the place where it waits for messages.
    pub machine: Machine,
    /// Where its receiver is.
    pub map: DdcMap,
    /// The rules for its board.
    pub rules: Rules,
}

/// Reads the image and finds its board: the one named, or the one it is recognised as.
///
/// # Errors
/// The file cannot be read, or no single board matches.
pub fn read(image: &str, board: Option<&str>) -> Result<(Vec<u8>, Board), String> {
    let flash = emu_core::dump::read(image).map_err(|e| format!("{image}: {e}"))?;
    let board = match board {
        Some(name) => Board::find(name),
        None => match Board::detect_embedded(&flash).map_err(|e| e.to_string())? {
            Decision::Matched(m) => embedded(&m.board),
            Decision::Ambiguous(ids) => return Err(format!("several board profiles match: {}", ids.join(", "))),
            Decision::Unknown(why) => return Err(why),
        },
    };
    let board = board.map_err(|e| e.to_string())?;
    let board = board.for_image(&flash).map_err(|e| e.to_string())?;
    Ok((flash, board))
}

/// The map of the board, or the one given.
///
/// # Errors
/// There is none, or it cannot be read.
pub fn map_for(board: &Board, file: Option<&str>) -> Result<DdcMap, String> {
    match file {
        Some(path) => {
            let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
            DdcMap::from_json(&text).map_err(|e| format!("{path}: {e}"))
        }
        None => DdcMap::for_board(board)
            .map_err(|e| e.to_string())?
            .ok_or_else(|| format!("{}; or give --map FILE", board.not_yet("DDC map", "ddc.json"))),
    }
}

/// Opens an image and runs it to the place where it waits for messages.
///
/// # Errors
/// As [`read`] and [`map_for`], or the firmware does not get that far.
pub fn boot(image: &str, o: &Overrides) -> Result<Firmware, String> {
    let (flash, board) = read(image, o.board.as_deref())?;
    let map = map_for(&board, o.map.as_deref())?;
    let rules = Rules::for_board(&board)?;
    if rules.one_message {
        return Err(
            "in the emulator this firmware version restarts itself after its first message, so these checks cannot \
                    judge it. Single questions work: `emu ddc IMAGE --get-vcp 0x10`"
                .into(),
        );
    }
    let pm_peer = o.no_pm_peer.map_or(rules.pm_peer, |off| !off);
    let limit = o.limit.or(rules.limit).unwrap_or(BOOT_LIMIT);
    let board = if pm_peer { board } else { board.without_pm_peer() };
    let mut machine = Machine::from_board(&flash, board).map_err(|e| e.to_string())?;
    match map.boot_steps {
        Some(n) => machine.step(n).map_err(|e| e.to_string())?,
        None => drop(machine.run_until(&[map.main_loop], limit).map_err(|e| {
            format!("the firmware did not get to the place where it waits for messages: {e}. Try a higher --limit than {limit}")
        })?),
    }
    if let Some(ticks) = rules.settle {
        machine.run_ticks(ticks, limit).map_err(|e| e.to_string())?;
        machine.run_until(&[map.main_loop], limit).map_err(|e| e.to_string())?;
    }
    Ok(Firmware { machine, map, rules })
}

/// `yes` or `no`.
///
/// # Errors
/// Anything else.
pub fn yes_no(name: &str, text: &str) -> Result<bool, String> {
    match text {
        "yes" => Ok(true),
        "no" => Ok(false),
        _ => Err(format!("{name}: yes or no, not {text:?}")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_map_is_the_boards_own_and_never_the_dells() {
        let ktc = map_for(&embedded("ktc-m27p20p").unwrap(), None).unwrap();
        assert_eq!(ktc.main_loop, 0x20_C037);
        for id in ["dell-s718ql", "lg-27gp950"] {
            assert!(map_for(&embedded(id).unwrap(), None).unwrap_err().contains("has no DDC map yet"), "{id}");
        }
    }

    #[test]
    fn only_yes_and_no() {
        assert_eq!((yes_no("--x", "yes"), yes_no("--x", "no")), (Ok(true), Ok(false)));
        assert!(yes_no("--x", "true").is_err());
    }
}
