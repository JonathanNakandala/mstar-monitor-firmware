//! Ignored tier: a DDC message delivered by an event reaches the LG 28MQ780 firmware the way the hardware delivers
//! it (IRQ 110, port status, FIFO bytes), and the firmware answers on its own: no poke of the gate byte 0x538f8d, no call
//! of the per-message server routine, no `DdcHost` buffer write. The reply is read the way `DdcHost` reads it (the hook on
//! the reply builder) and compared with the `DdcHost` result for the same message. Each test skips with a message when the
//! image is absent (nothing of the firmware is in the repository). Read-only messages only. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::HookAction;
use emu_machine::events::{Schedule, TxTap};
use emu_machine::*;
use emu_testkit::repo_file;
use std::cell::Cell;
use std::rc::Rc;

const ID: &str = "lg-28mq780";
/// The application's DDC poll, only called while the gate byte is nonzero.
const POLL: u32 = 0x20_BDCD;
/// The poll's message parser (the `DdcMap` parser).
const PARSER: u32 = 0x26_1B9B;
/// The gate byte the main function tests before calling the poll.
const GATE: u32 = 0x53_8F8D;
/// Hardware DDC port 2: the port of the selected input (logical port 2), where the events deliver.
const PORT: u32 = 2;
const STATES: u32 = 0x53_7570;
/// The bridge write routine `(xdata address, byte)` and the transmit FIFO of port 2 (0x4700 + 0x400, `0x20ab81(2, 1)`).
const TX_WRITE: u32 = 0x20_C65F;
const TX_BASE: u32 = 0x4B00;
const MESSAGES: [(&str, &[u8]); 4] = [
    ("ddc_get_vcp_10", &[0x01, 0x10]),
    ("ddc_get_vcp_03", &[0x01, 0x03]),
    ("ddc_timing_report", &[0x07]),
    ("ddc_capabilities_0", &[0xF3, 0x00, 0x00]),
];

fn image() -> Option<Vec<u8>> {
    let root = repo_file("firmware-library/mstar/mst9u4/lg-28mq780")?;
    for e in std::fs::read_dir(root).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains("3.03_update-image") && e.path().extension().is_some_and(|x| x == "bin") {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    eprintln!("skip: no LG 28MQ780 3.03 update image");
    None
}

fn map() -> DdcMap {
    let path = repo_file("emulator-rs/data/ddc/lg-28mq780.json").unwrap();
    DdcMap::from_json(&std::fs::read_to_string(path).unwrap()).unwrap()
}

/// A machine at the first main-loop pass, its snapshot, and the pass address.
fn booted() -> Option<(Machine, Vec<u8>, u32)> {
    let mut m = Machine::from_board(&image()?, embedded(ID).unwrap()).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 600_000_000).unwrap();
    let snapshot = m.snapshot();
    Some((m, snapshot, main_loop))
}

fn counter(m: &mut Machine, at: u32) -> Rc<Cell<u64>> {
    let n = Rc::new(Cell::new(0));
    let c = Rc::clone(&n);
    m.cpu.add_hook(
        at,
        Box::new(move |_, _| {
            c.set(c.get() + 1);
            Ok(HookAction::Run)
        }),
    );
    n
}

fn byte(m: &Machine, a: u32) -> u8 {
    m.read_memory(a, 1).unwrap()[0]
}

/// What one delivered message came to.
struct Outcome {
    reply: Vec<u8>,
    polls: u64,
    parsed: u64,
    gate: u8,
    state: u8,
    post_insns: u64,
    reply_insns: u64,
}

/// Restores `snapshot`, delivers `event` by `post`, runs main-loop passes until the reply builder has run.
fn deliver(m: &mut Machine, snapshot: &[u8], post: &dyn Fn(&mut Machine)) -> Outcome {
    m.restore(snapshot).unwrap();
    m.attach_events(&Schedule::default()).unwrap();
    let (polls, parsed) = (counter(m, POLL), counter(m, PARSER));
    let tap = TxTap::install(m, TX_WRITE, TX_BASE);
    let start = m.cpu.icount;
    post(m);
    let post_insns = m.cpu.icount - start;
    let state = byte(m, STATES + PORT);
    let mut chunks = 0;
    while tap.replies().is_empty() && chunks < 100 {
        m.step(100_000).unwrap();
        chunks += 1;
    }
    let reply = tap.replies().last().cloned().unwrap_or_default();
    let out = Outcome {
        reply,
        polls: polls.get(),
        parsed: parsed.get(),
        gate: byte(m, GATE),
        state,
        post_insns,
        reply_insns: tap.started_at().first().map_or(0, |at| at - start),
    };
    tap.remove(m);
    out
}

#[test]
#[ignore = "boots the LG 28MQ780 image (about 105M instructions)"]
fn a_get_vcp_by_event_is_answered_by_the_firmware_itself() {
    let Some((mut m, snapshot, _)) = booted() else { return };
    assert_eq!(byte(&m, GATE), 0);
    let o = deliver(&mut m, &snapshot, &|m| m.post_event("ddc_get_vcp_10").unwrap());
    // The firmware's own interrupt handler took the message: its state byte says "complete" and its buffer holds the frame.
    assert_eq!(o.state, 5, "state byte 0x537572 after the interrupt");
    // The application's own idle task answered: a Get VCP 0x10 reply (opcode 2, result 0, code 0x10).
    assert_eq!(&o.reply[1..4], &[0x02, 0x00, 0x10], "reply {:02x?}", o.reply);
    assert_eq!(o.reply[0] & 0x80, 0x80);
    assert_eq!(o.reply.len(), usize::from(o.reply[0] & 0x7F) + 2);
    // Without the gate and the poll: nothing set the byte and the poll never ran, the poll's parser was not entered.
    assert_eq!(
        (o.gate, o.polls, o.parsed),
        (0, 0, 0),
        "the gate stays 0; the poll and its parser are not on this path"
    );
    eprintln!(
        "LG get_vcp_10: reply {:02x?}, interrupt {} insns, reply after {} insns",
        o.reply, o.post_insns, o.reply_insns
    );
}

#[test]
#[ignore = "boots the LG 28MQ780 image (about 105M instructions)"]
fn the_event_route_answers_what_the_server_routine_route_only_answers_with_a_null_message() {
    let Some((mut m, snapshot, _)) = booted() else { return };
    for (event, payload) in MESSAGES {
        let o = deliver(&mut m, &snapshot, &|m| m.post_event(event).unwrap());
        // The timing report is taken by its handler 0x29fd08 and not answered while there is no video signal [I].
        let framed = o.reply.first().is_some_and(|l| o.reply.len() == usize::from(l & 0x7F) + 2);
        assert_eq!(framed, event != "ddc_timing_report", "{event}: reply {:02x?}", o.reply);
        assert_eq!((o.gate, o.polls, o.parsed), (0, 0, 0), "{event}");
        // The same message through `DdcHost` (poll parser 0x261b9b via the server routine) is answered with a null
        // message on every port: that route is the service-mode handler, not the application's own DDC task.
        for port in [0, PORT] {
            m.restore(&snapshot).unwrap();
            let r = DdcHost::with_map(&mut m, &[], map()).send(payload, port, 2).unwrap();
            assert_eq!((r.ended.as_str(), r.reply.as_slice()), ("replied", &[0x80, 0xBE][..]), "{event} port {port}");
        }
        eprintln!(
            "LG {event}: event reply {:02x?} (interrupt {} insns, reply after {} insns); DdcHost: 80 be",
            o.reply, o.post_insns, o.reply_insns
        );
    }
}

#[test]
#[ignore = "boots the LG 28MQ780 image (about 105M instructions)"]
fn a_scheduled_message_is_delivered_at_its_time_and_the_run_is_deterministic() {
    let Some((mut m, snapshot, _)) = booted() else { return };
    let text = r#"{"schema": "emu.events/1", "board": "lg-28mq780", "events": [
        {"at": {"insns": 100000}, "event": "ddc_get_vcp_10"},
        {"at": {"insns": 6000000}, "event": "ddc_get_vcp_10", "payload": [1, 22]}]}"#;
    let mut results = Vec::new();
    for _ in 0..2 {
        m.restore(&snapshot).unwrap();
        let schedule = Schedule::parse(text, ID, &m.board().events).unwrap();
        m.attach_events(&schedule).unwrap();
        let tap = TxTap::install(&mut m, TX_WRITE, TX_BASE);
        m.step(12_000_000).unwrap();
        let replies = tap.replies();
        tap.remove(&mut m);
        results.push((digest(&m.state_fields_with(false, true)), replies, m.events_fired()));
    }
    assert_eq!(results[0], results[1], "the same schedule on the same snapshot gives the same machine and replies");
    let (_, replies, fired) = &results[0];
    assert_eq!(fired.len(), 2);
    assert_eq!(replies.len(), 2, "one reply per message: {replies:02x?}");
    assert_eq!(&replies[0][1..4], &[0x02, 0x00, 0x10]);
    assert_eq!(&replies[1][1..4], &[0x02, 0x00, 0x16], "the payload of the entry replaced the profile's");
}
