//! The LG companion microcontroller's read messages, sent to the LG scaler firmware in the emulator, and the
//! replies compared with what the microcontroller expects. The frames and the per-board addresses are in
//! `emulator-rs/data/companion/lg-nxp-startup.json`.
//!
//! Delivery differs per board. On the 28MQ780 it is the real receive path: the profile's `ddc` event (IRQ 110, port
//! status, FIFO bytes) with the source byte and payload replaced, and the firmware's own interrupt handler and idle
//! task do the rest. The event builds its checksum for source 0x51 only, so the FIFO bytes are served by this test's
//! own hook with the checksum the microcontroller would send, and the event's read hook is pointed at an address that
//! never runs. On the 27GP950 the port the firmware treats as its own (logical 2) is hardware port 0, whose interrupt
//! registers are not modelled: the message and the "complete" state are written into that port's receive buffer (as
//! `DdcHost` does) and the firmware's own idle task takes it from there.
//!
//! Read messages only. Serial-number replies are never printed. Each test skips when the image is absent. Emulator only.
//!
//! `cargo test --release -p emu-machine --test companion -- --ignored --nocapture`
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]
#![allow(clippy::many_single_char_names, clippy::too_many_lines, clippy::chunks_exact_to_as_chunks)]

mod companion_support;
use companion_support::*;

use emu_aeon_exec::HookAction;
use emu_machine::events::Schedule;
use emu_machine::*;
use emu_testkit::repo_file;
use serde_json::Value;
use std::cell::{Cell, RefCell};
use std::collections::BTreeMap;
use std::rc::Rc;

const DATA: &str = "emulator-rs/data/companion/lg-nxp-startup.json";
/// An address no code runs at: where the event's own FIFO hook goes.
const NOWHERE: u32 = 0xffff_ff00;
const CHUNK: u64 = 100_000;

fn data() -> Value {
    serde_json::from_str(&std::fs::read_to_string(repo_file(DATA).unwrap()).unwrap()).unwrap()
}

fn num(v: &Value) -> u32 {
    let s = v.as_str().unwrap().trim_start_matches("0x");
    u32::from_str_radix(s, 16).unwrap()
}

fn hex(v: &Value) -> Vec<u8> {
    v.as_str().unwrap().split_whitespace().map(|b| u8::from_str_radix(b, 16).unwrap()).collect()
}

fn image(board: &Value) -> Option<Vec<u8>> {
    let dir = repo_file(board["image_dir"].as_str().unwrap())?;
    let want = board["image_name_has"].as_str().unwrap();
    for e in std::fs::read_dir(dir).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains(want) && e.path().extension().is_some_and(|x| x == "bin") {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    None
}

fn checksum_ok(reply: &[u8]) -> bool {
    let seed = if reply.first() == Some(&0x6e) { 0x50 } else { 0x3e };
    reply.split_last().is_some_and(|(last, body)| body.iter().fold(seed, |c, b| c ^ b) == *last)
}

/// The reply as it may be printed: a secret one only as what kind of bytes it holds.
fn shown(reply: &[u8], secret: bool) -> String {
    if !secret {
        return format!("{reply:02x?}");
    }
    let data = &reply[..reply.len().saturating_sub(1)];
    let count = |f: fn(u8) -> bool| data.iter().filter(|b| f(**b)).count();
    format!(
        "(withheld: {} data bytes; {} zero, {} 0xff, {} printable)",
        data.len(),
        count(|b| b == 0),
        count(|b| b == 0xff),
        count(|b| b.is_ascii_graphic())
    )
}

fn startup(id: &str) {
    let Some(mut c) = Companion::boot(id) else { return };
    let d = data();
    let mut mismatched = Vec::new();
    for f in d["startup"].as_array().unwrap() {
        let (name, message) = (f["id"].as_str().unwrap(), hex(&f["bytes"]));
        let before = c.dispatched.get();
        let reply = c.send(&message);
        let want = f["reply_len"].as_u64().unwrap() as usize;
        let secret = f["secret"].as_bool().unwrap_or(false);
        let ok = checksum_ok(&reply);
        eprintln!(
            "{id} {name}: {} of {want} bytes, checksum {}, side dispatcher {}: {}",
            reply.len(),
            if ok { "good" } else { "BAD" },
            c.dispatched.get() - before,
            shown(&reply, secret),
        );
        assert!(ok, "{name}: no reply or a bad checksum");
        assert_eq!(c.dispatched.get() - before, u32::from(message[0] == 0x50), "{name}: dispatcher entries");
        if f["kind"] == "vcp" {
            // 6E, 0x80 | 8, Get VCP reply opcode, result, the code asked for.
            assert_eq!(&reply[..3], &[0x6e, 0x88, 0x02], "{name}");
            assert_eq!((reply[3], reply[4]), (0, message[3]), "{name}: result and code");
        }
        if reply.len() != want {
            mismatched.push((name.to_owned(), reply.len()));
        }
        if name == "fan_and_sensor_table" {
            table(id, &reply);
            // With erased settings the panel type selects no table. Told a type that has one (forced, not what this
            // machine is), the reply has contents to hold against the microcontroller's layout.
            c.panel_type.set(Some(5));
            let forced = c.send(&message);
            c.panel_type.set(None);
            assert!(checksum_ok(&forced) && forced.len() == want, "forced table {forced:02x?}");
            eprintln!("{id} table with panel type forced to 5: {forced:02x?}");
            table(id, &forced);
        }
    }
    // The 16-byte read of the luminance is the one length the scaler does not send.
    assert_eq!(mismatched, [("luminance".to_owned(), 11)]);

    // The same read with the reply routine believing another port is its own: it puts a header in front.
    if d["boards"][id].get("own_port_fn").is_some() {
        c.foreign.set(true);
        let wrapped = c.send(&hex(&d["startup"][1]["bytes"]));
        c.foreign.set(false);
        eprintln!("{id} model_name on a port that is not the scaler's own: {wrapped:02x?}");
        assert_ne!(wrapped.len(), 11);
    }

    status(id, &mut c);
}

/// The fan and light-sensor table in the microcontroller's layout.
fn table(id: &str, reply: &[u8]) {
    let (ms, gain) = (u16::from_le_bytes([reply[1], reply[2]]), reply[3]);
    let (fans, entries) = (reply[4] & 0x0f, usize::from(reply[4] >> 4));
    eprintln!("{id} table: version {}, {ms} ms, gain {gain}, {fans} fans, {entries} entries", reply[0]);
    assert!(5 + 4 * entries < reply.len(), "the table does not fit the reply");
    for e in reply[5..5 + 4 * entries].chunks_exact(4) {
        eprintln!("{id}   {} rpm, duty {}, {:#04x}", u16::from_le_bytes([e[0], e[1]]), e[2], e[3]);
    }
}

/// The request line and the status-word read behind it (the board that has them).
fn status(id: &str, c: &mut Companion) {
    let d = data();
    let s = &d["status"];
    if !s["boards"].as_array().unwrap().iter().any(|b| b == id) {
        return;
    }
    c.m.step(50_000_000).unwrap();
    eprintln!("{id} request line writes since power-on (instruction, value): {:?}", c.line.borrow());
    for _ in 0..2 {
        let reply = c.send(&hex(&s["bytes"]));
        assert_eq!(reply.len() as u64, s["reply_len"].as_u64().unwrap(), "status reply {reply:02x?}");
        assert!(checksum_ok(&reply), "status reply {reply:02x?}");
        let word = u16::from_be_bytes([reply[0], reply[1]]);
        eprintln!(
            "{id} status word {word:#06x}: bit14 {}, mask 0x300c {:#x}, bit7 {}, bit15 {}, on {}",
            word >> 14 & 1,
            word & 0x300c,
            word >> 7 & 1,
            word >> 15,
            word & 1
        );
    }
    eprintln!("{id} request line writes after the reads: {}", c.line.borrow().len());
}

#[test]
#[ignore = "boots the LG 28MQ780 image (about 105M instructions)"]
fn the_28mq780_answers_the_companion_start_up_reads() {
    startup("lg-28mq780");
}

#[test]
#[ignore = "boots the LG 27GP950 image (about 110M instructions)"]
fn the_27gp950_answers_the_companion_start_up_reads_and_the_status_word() {
    startup("lg-27gp950");
}
