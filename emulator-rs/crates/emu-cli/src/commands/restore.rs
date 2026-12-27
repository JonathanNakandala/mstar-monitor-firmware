//! `emu restore <flash> <snapshot> [--steps N] [--record N]`: restore onto a machine built the same way, optionally run on.
//! The file is a bare snapshot (`emu snapshot`) or a checked state file of the window (`.emst`): the latter is refused
//! unless its build, board and image match this run, so a state is never restored onto the wrong machine.

use crate::cli::RestoreArgs;
use crate::errors::usage;
use crate::exec::stop;
use crate::{format, load, record};
use emu_core::EmuResult;
use emu_keys::{Cmd, Driver};
use emu_machine::{Machine, statefile};
use emu_window::source_attach::{SourceAttach, attach};

/// Taps the `--press` keys with the key driver (the window's own way of posting them).
fn tap_keys(a: &RestoreArgs, m: &mut Machine, board: &str) -> EmuResult<()> {
    if a.press.is_empty() {
        return Ok(());
    }
    let map = emu_osd::OsdMap::for_board(board);
    let mut driver = Driver::start(m, crate::keys::probe(map.as_ref()), u32::MAX)?;
    for key in &a.press {
        driver.exec(m, &Cmd::Tap { key: key.clone(), hold: 500, gap: a.wait }, &mut |_| {})?;
    }
    Ok(())
}

/// Runs the command.
pub fn run(a: &RestoreArgs) -> anyhow::Result<u8> {
    let data = load::read_file(&a.snapshot)?;
    let (flash, board) = load::flash_and_board(&a.image)?;
    let mut m = load::machine(&a.image)?;
    let image = statefile::sha256(&flash);
    let bad = |e: String| usage(format!("{}: {e}", a.snapshot.display()));
    if statefile::is_state(&data) {
        let (snapshot, side) = statefile::decode(&data, &board.id, &image).map_err(bad)?;
        // a state saved with a source schedule attached restores only under the same schedule
        let side: serde_json::Value = serde_json::from_slice(side).map_err(|e| bad(e.to_string()))?;
        if let Some(doc) = SourceAttach::from_side_car(&side).schedule {
            attach(&mut m, &doc).map_err(bad)?;
        }
        m.restore(snapshot).map_err(|e| bad(e.to_string()))?;
    } else {
        m.restore(&data).map_err(|e| bad(e.to_string()))?;
    }
    if let Some(n) = a.record {
        m.record_blocks(n);
    }
    let ran = tap_keys(a, &mut m, &board.id).and_then(|()| if a.steps > 0 { m.step(a.steps) } else { Ok(()) });
    if a.record.is_some() {
        let why = ran.as_ref().err().map_or_else(|| "ran to the end of --steps".to_owned(), ToString::to_string);
        print!("{}", emu_window::report::build(&m, &why, &image));
    }
    ran.map_err(|e| stop(&m, e))?;
    if a.json {
        println!("{}", record::of_machine(&m, "restore", true));
    } else {
        println!("{}", format::summary(&m));
    }
    Ok(0)
}
