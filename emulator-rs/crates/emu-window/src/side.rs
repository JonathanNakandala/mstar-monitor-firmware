//! The files beside a board's profile (its menu map and its video inputs): from the board's own folder, or built in. One place
//! for `emu run`, `emu serve` and the window.

use emu_machine::Board;
use emu_osd::OsdMap;
use emu_source::{SourceMap, embedded_map};

/// The video inputs of `board`; `None` if nobody has found them.
///
/// # Errors
/// The folder's `sources.json` cannot be read or parsed.
pub fn source_map(board: &Board) -> Result<Option<SourceMap>, String> {
    if !board.in_folder() {
        return embedded_map(&board.id).map_err(|e| e.to_string());
    }
    let Some(text) = board.side("sources.json").map_err(|e| e.to_string())? else { return Ok(None) };
    let map = SourceMap::parse(&text).map_err(|e| format!("sources.json of {}: {e}", board.id))?;
    same_board(board, &map.board, "sources.json")?;
    Ok(Some(map))
}

/// The menu map of `board`, except the Samsung's (it depends on the build); `None` if nobody has made one.
///
/// # Errors
/// The folder's `osd.json` cannot be read or parsed.
pub fn osd_map(board: &Board) -> Result<Option<OsdMap>, String> {
    if !board.in_folder() {
        let id = &board.id;
        return Ok(OsdMap::for_board(id).or_else(|| OsdMap::embedded_up3218k(id)).or_else(|| OsdMap::embedded_gop(id)));
    }
    let Some(text) = board.side("osd.json").map_err(|e| e.to_string())? else { return Ok(None) };
    let map = OsdMap::parse(&text).map_err(|e| format!("osd.json of {}: {e}", board.id))?;
    same_board(board, &map.board, "osd.json")?;
    Ok(Some(map))
}

fn same_board(board: &Board, named: &str, file: &str) -> Result<(), String> {
    if named == board.id {
        return Ok(());
    }
    Err(format!("{file} is for board {named:?}, the folder's profile is {:?}", board.id))
}
