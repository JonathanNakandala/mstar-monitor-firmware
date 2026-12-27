//! Delivering a `ddc` event, on a made-up board (a nop-sled flash whose interrupt vector is one hook). Default tier,
//! no firmware: what the firmware would see in the registers, the FIFO and the interrupt status while the vector runs, the
//! errors that leave the machine untouched, determinism, snapshot and restore. Emulator only; read-only DDC messages.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::HookAction;
use emu_aeon_exec::spr::SR;
use emu_core::{Addr, Width};
use emu_devices::ddc::request;
use emu_machine::events::Schedule;
use emu_machine::{Board, Machine, digest, registers_path};
use emu_testkit::repo_file;
use serde_json::{Value, json};
use std::cell::RefCell;
use std::rc::Rc;

const VECTOR: u32 = 0x30_0000;
const BRIDGE: u32 = 0x30_0A00;
const POINTER: u32 = 0xA000_7DA4;
const STATUS: u32 = 0xA000_7CA8;
const IRQ_STATUS: u32 = 0xA020_32F8;
const FIFO: u32 = 0x4880;

fn dell() -> Value {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

fn effect() -> Value {
    json!({"kind": "ddc", "payload": ["0x01", "0x10"], "xdata_read": BRIDGE, "fifo_base": FIFO, "fifo_size": 128,
        "pointer": {"address": POINTER, "value": 0, "width": 2},
        "registers": [{"address": STATUS, "value": "0x88", "width": 1}],
        "irq": {"spr_bit": 3, "status": {"address": IRQ_STATUS, "value": "0x4000", "width": 4}},
        "reads": "test only: made-up board"})
}

/// What the vector (a hook on the made-up board) saw while it ran.
#[derive(Debug, Default, PartialEq, Eq)]
struct Seen {
    pointer: u32,
    status: u32,
    irq: u32,
    pending: u32,
    calls: u32,
}

fn board() -> Board {
    let mut v = dell();
    v["events"] = json!({"status": "proposed", "events": {"rx": {"what": "x", "effects": [effect()]}}});
    v["interrupt"]["handler"] = json!(VECTOR);
    v["interrupt"]["tick_word"] = json!(0x30_0100);
    for (i, key) in ["delay_busy", "delay_ms", "assert", "flash_read", "main_loop", "standby", "pm_read", "module_load"]
        .into_iter()
        .enumerate()
    {
        v["hooks"][key] = json!(0x30_0200 + 0x100 * i as u32);
    }
    Board::parse(&v.to_string()).unwrap()
}

fn machine() -> Option<(Machine, Rc<RefCell<Seen>>)> {
    registers_path()?;
    let mut m = Machine::from_board(&vec![0xABu8; 0x0100_0000], board()).unwrap();
    m.map.control().set_xip(false);
    m.cpu.sprs.set(SR, 3);
    m.cpu.sprs.set(0x4800, 0x0C);
    let seen = Rc::new(RefCell::new(Seen::default()));
    let s = Rc::clone(&seen);
    m.cpu.add_hook(
        VECTOR,
        Box::new(move |c, mem| {
            if c.sprs.get(0x4802) & 8 == 0 {
                return Ok(HookAction::Goto(c.r[9]));
            }
            let mut s = s.borrow_mut();
            s.pointer = mem.load(Addr::new(POINTER), Width::Half)?;
            s.status = mem.load(Addr::new(STATUS), Width::Byte)?;
            s.irq = mem.load(Addr::new(IRQ_STATUS), Width::Word)?;
            s.pending = c.sprs.get(0x4802);
            s.calls += 1;
            Ok(HookAction::Goto(c.r[9]))
        }),
    );
    Some((m, seen))
}

fn read_fifo(m: &mut Machine, n: usize) -> Vec<u8> {
    (0..n as u32)
        .map(|i| {
            m.call(BRIDGE, &[FIFO + i], &[], 10_000).unwrap();
            m.cpu.r[3] as u8
        })
        .collect()
}

fn attached(m: &mut Machine) {
    m.attach_events(&Schedule::default()).unwrap();
}

#[test]
fn a_ddc_event_shows_the_firmware_the_registers_the_fifo_and_the_interrupt() {
    let Some((mut m, seen)) = machine() else { return };
    attached(&mut m);
    m.post_event("rx").unwrap();
    let frame = request(&[0x01, 0x10]).unwrap();
    let last = frame.len() as u32;
    assert_eq!(*seen.borrow(), Seen { pointer: last, status: 0x88, irq: 0x4000, pending: 0x08, calls: 1 });
    assert_eq!(read_fifo(&mut m, 5), [&[0x51u8][..], &frame].concat(), "host address, length byte, data, checksum");
    // Held for the one interrupt only: the pending bit is gone again.
    assert_eq!(m.cpu.sprs.get(0x4802), 0);
    assert_eq!(m.events_fired().len(), 1);
}

#[test]
fn the_payload_of_a_post_replaces_the_profiles_and_must_fit() {
    let Some((mut m, seen)) = machine() else { return };
    attached(&mut m);
    m.post_ddc("rx", &[0xF3, 0, 0]).unwrap();
    let frame = request(&[0xF3, 0, 0]).unwrap();
    assert_eq!(seen.borrow().pointer, frame.len() as u32);
    assert_eq!(read_fifo(&mut m, 6), [&[0x51u8][..], &frame].concat());
    let err = m.post_ddc("rx", &[1; 127]).unwrap_err().to_string();
    assert!(err.contains("does not fit the 128-byte receive FIFO"), "{err}");
}

#[test]
fn a_ddc_event_needs_unmasked_interrupts_and_a_free_bridge_routine() {
    let Some((mut m, _)) = machine() else { return };
    let plain = m.snapshot();
    m.cpu.sprs.set(0x4800, 0);
    let err = m.post_event("rx").unwrap_err().to_string();
    assert!(err.contains("line 3 is masked"), "{err}");
    m.cpu.sprs.set(0x4800, 0x08);
    m.cpu.sprs.set(SR, 0);
    let err = m.post_event("rx").unwrap_err().to_string();
    assert!(err.contains("interrupts are not enabled"), "{err}");
    m.cpu.sprs.set(SR, 3);
    m.cpu.sprs.set(0x4800, 0x0C);
    assert_eq!(m.snapshot(), plain, "a refused message starts no event state");
    m.cpu.add_hook(BRIDGE, Box::new(|_, _| Ok(HookAction::Run)));
    let err = m.post_event("rx").unwrap_err().to_string();
    assert!(err.contains("a hook is already installed at the bridge read routine"), "{err}");
}

fn scheduled(m: &Machine) -> Schedule {
    let text = json!({"schema": "emu.events/1", "events": [
        {"at": {"insns": 800}, "event": "rx", "payload": [1, 16]},
        {"at": {"insns": 3000}, "event": "rx", "payload": [7]}]})
    .to_string();
    Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()
}

fn run_scheduled() -> Option<([u8; 32], Vec<u8>, u32)> {
    let (mut m, seen) = machine()?;
    let s = scheduled(&m);
    m.attach_events(&s).unwrap();
    m.step(5000).unwrap();
    let calls = seen.borrow().calls;
    Some((digest(&m.state_fields_with(false, true)), read_fifo(&mut m, 4), calls))
}

#[test]
fn scheduled_ddc_events_are_deterministic_and_the_last_message_stays_in_the_fifo() {
    let (a, b) = (run_scheduled(), run_scheduled());
    if a.is_none() {
        return;
    }
    assert_eq!(a, b);
    let (_, fifo, calls) = a.unwrap();
    assert_eq!(calls, 2);
    assert_eq!(fifo, [0x51, 0x81, 0x07, request(&[7]).unwrap()[2]], "the timing report replaced the Get VCP");
}

#[test]
fn a_snapshot_carries_the_fifo_and_a_restore_brings_the_hook_back() {
    let Some((mut m, _)) = machine() else { return };
    let s = scheduled(&m);
    m.attach_events(&s).unwrap();
    let before = m.snapshot();
    m.step(5000).unwrap();
    let after = m.snapshot();
    assert!(after.len() > before.len(), "the FIFO is in the trailer once a ddc event has fired");
    let mut other = machine().unwrap().0;
    other.attach_events(&s).unwrap();
    other.restore(&after).unwrap();
    assert_eq!(read_fifo(&mut other, 4), read_fifo(&mut m, 4), "the hook is installed again");
    other.restore(&before).unwrap();
    assert!(!other.cpu.has_hook(BRIDGE), "no FIFO, no hook before the first event");
}

#[test]
fn without_a_ddc_event_the_snapshot_bytes_are_those_of_a_machine_with_only_the_schedule() {
    let Some((mut m, _)) = machine() else { return };
    let text = json!({"schema": "emu.events/1", "events": []}).to_string();
    let empty = Schedule::parse(&text, &m.board().id, &m.board().events).unwrap();
    m.attach_events(&empty).unwrap();
    let with_schedule = m.snapshot();
    m.detach_events();
    let plain = m.snapshot();
    assert!(with_schedule.len() > plain.len());
    assert!(with_schedule.windows(4).all(|w| w != 0x4F46_4946u32.to_le_bytes()), "no FIFO section");
}
