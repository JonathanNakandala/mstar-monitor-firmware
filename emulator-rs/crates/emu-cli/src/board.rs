//! Choosing the board profile for an image: `--board auto|ID|FILE`, the printed decision, the refusal.

use crate::cli::Image;
use crate::errors::usage;
use emu_machine::{Board, Decision, Status};

/// Resolves the profile for `flash` and prints the decision (one line, stderr). `auto` detects from the image; an image
/// no profile matches is refused (never taken for another monitor).
pub fn resolve(image: &Image, flash: &[u8]) -> anyhow::Result<Board> {
    let choice = image.board.as_str();
    if choice != "auto" {
        let board = by_name(choice)?;
        if board.status("identify") == Some(Status::Guess) {
            eprintln!(
                "board: {} (guesses only: nothing is known about this board, and no result of this run is a fact about it)",
                board.id
            );
            return Ok(board);
        }
        let verdict = board
            .check_image(flash)
            .map_or_else(|why| format!("image does not match: {why}"), |_| "image matches".into());
        eprintln!("board: {} (explicit --board; {verdict})", board.id);
        return Ok(board);
    }
    match Board::detect_embedded(flash).map_err(|e| usage(e.to_string()))? {
        Decision::Matched(m) => {
            eprintln!("board: {} (auto-detected, {} identity checks matched)", m.board, m.reasons.len());
            by_name(&m.board)
        }
        Decision::Ambiguous(ids) => {
            Err(usage(format!("board: several profiles match ({}); pick one with --board", ids.join(", "))))
        }
        Decision::Unknown(why) => Err(usage(format!("board: {why}"))),
    }
}

/// A built-in id, a board folder, a profile file, or a name in the `MSTAR_BOARDS` folders ([`Board::find`]).
pub fn by_name(name: &str) -> anyhow::Result<Board> {
    Board::find(name).map_err(|e| usage(e.to_string()))
}
