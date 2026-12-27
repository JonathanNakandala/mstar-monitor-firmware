//! Boots of a damaged Dell UP2718Q scratch image with a chosen power-on DRAM content.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_core::EmuError;

use emu_machine::{DELL_ID, Machine, MemoryWindow, ScratchFlash, Session, embedded};

pub const SECTOR: u32 = 0x1000;
/// The word the deflate error path stores `0xbeef` to. The stock map has nothing there, so a run stops on it. A
/// scratch window here lets the run go on, and the stored value then says that a decompression failed.
pub const ERROR_WORD: u32 = 0xbf20_6704;
const WINDOW_AT: u32 = 0xbf20_6000;
/// Uncached DRAM alias; the DRAM behind it is 256 MiB.
const DRAM: u32 = 0x8000_0000;
const DRAM_BYTES: u32 = 0x1000_0000;
/// The emulator's own fill: DRAM "as left".
pub const AS_LEFT: u8 = 0x5a;
/// A stock boot reaches its main loop after about 275 million instructions; a boot that has not by this is stuck.
pub const LIMIT: u64 = 400_000_000;
/// Instructions run past the first main-loop pass, to catch a late stop.
const AFTER: u64 = 20_000_000;

pub struct Boot {
    pub verdict: &'static str,
    pub icount: u64,
    /// A decompression reported a bad stream.
    pub bad_stream: bool,
    pub detail: String,
}

/// A machine whose DRAM holds `fill` everywhere at power-on.
pub fn machine(image: &ScratchFlash, fill: u8, error_word: bool) -> Machine {
    let mut board = embedded(DELL_ID).unwrap();
    if error_word {
        board.memory_windows.push(MemoryWindow { base: WINDOW_AT, size: SECTOR, fill: 0 });
    }
    let mut m = Machine::from_board(image.image(), board).unwrap();
    if fill != AS_LEFT {
        let chunk = vec![fill; 1 << 20];
        for at in (0..DRAM_BYTES).step_by(chunk.len()) {
            m.write_memory(DRAM + at, &chunk).unwrap();
        }
    }
    m
}

fn class(e: &EmuError) -> &'static str {
    match e {
        EmuError::CrcLoop(_) => "crc-loop",
        _ => "stops",
    }
}

fn bad_stream(m: &Machine) -> bool {
    m.read_memory(ERROR_WORD, 4).is_ok_and(|w| w.iter().any(|&b| b != 0))
}

/// Boots to the main loop, runs on, and comes back to it.
pub fn boot(image: &ScratchFlash, fill: u8, error_word: bool) -> (Boot, Machine) {
    let mut m = machine(image, fill, error_word);
    let main = m.main_loop().unwrap();
    let outcome = m.run_until(&[main], LIMIT).map(|_| m.cpu.icount).and_then(|at| {
        m.step(AFTER)?;
        m.run_until(&[main], LIMIT)?;
        Ok(at)
    });
    let flag = error_word && bad_stream(&m);
    let b = match outcome {
        Ok(at) => Boot { verdict: "boots", icount: at, bad_stream: flag, detail: String::new() },
        Err(e) => Boot {
            verdict: class(&e),
            icount: m.cpu.icount,
            bad_stream: flag,
            detail: format!("pc {:#x}: {e}", m.cpu.pc),
        },
    };
    (b, m)
}

/// After a good boot: a `DisplayPort` source, the menu key, and `ticks` of run time. Returns what stopped it, if any.
pub fn open_menu(m: &mut Machine) -> String {
    use emu_machine::events::Schedule;
    let entries: Vec<String> = [(0, "source_plug_dp1"), (2000, "key_press_menu"), (2300, "key_release_all")]
        .iter()
        .chain(&[(4000, "key_press_menu"), (4300, "key_release_all")])
        .map(|(t, e)| format!(r#"{{"at":{{"ticks":{t}}},"event":"{e}"}}"#))
        .collect();
    let text = format!(r#"{{"schema":"emu.events/1","events":[{}]}}"#, entries.join(","));
    let schedule = Schedule::parse(&text, &m.board().id, &m.board().events).unwrap();
    m.attach_events(&schedule).unwrap();
    let mut session = Session::attach(m, true).unwrap();
    let ran = session.run(m, 8000);
    let flag = if bad_stream(m) { " bad-stream" } else { "" };
    match ran {
        Ok(end) => format!("{end:?}{flag}"),
        Err(e) => format!("stops pc {:#x}: {e}{flag}", m.cpu.pc),
    }
}
