//! DDC dispatch: the stock parser answers standard and vendor messages, a vendor register read gets the pipe base
//! added to its handle, and a bank can be declared absent. Beyond the
//! five messages `ddc_host.rs` checks against the reference emulator states: nine messages, and the absent bank, each from the patched
//! image restored at its first main-loop call, with Python's reply, ending and hang address recorded once in
//! `tests/data/accuracy_goldens.json`.
//! `#[ignore]`d (boots 68 million instructions; needs the flash dump and the reference emulator's `patched_diff.json`).
//! `cargo test --release -p emu-machine --test ddc_dispatch -- --include-ignored --nocapture`
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::format_push_string)]

mod common;

use common::{patched_image, stock_image};
use emu_machine::cache::{self, BootTarget};
use emu_machine::{DdcHost, DdcReply, Machine};
use emu_testkit::skip_unless;
use serde_json::Value;
use std::cell::{Cell, RefCell};
use std::rc::Rc;

fn all_goldens() -> Value {
    let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/data/accuracy_goldens.json");
    let g: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    g
}

fn goldens() -> Value {
    all_goldens()["ddc"].clone()
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut out, b| {
        out.push_str(&format!("{b:02x}"));
        out
    })
}

/// The machine at its first main-loop call and the snapshot each message starts from.
fn at_main_loop() -> Option<(Machine, Vec<u8>)> {
    let image = patched_image(&stock_image()?)?;
    let m = cache::booted(&image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let snapshot = m.snapshot();
    Some((m, snapshot))
}

fn send(m: &mut Machine, snapshot: &[u8], absent: &[u32], what: &str) -> DdcReply {
    m.restore(snapshot).unwrap();
    let mut host = DdcHost::new(m, absent);
    match what {
        "get_vcp_10" => host.get_vcp(0x10, 0),
        "get_vcp_12" => host.get_vcp(0x12, 0),
        "get_vcp_60" => host.get_vcp(0x60, 0),
        "get_vcp_df" => host.get_vcp(0xDF, 0),
        "set_vcp_10_30" => host.set_vcp(0x10, 30, 0),
        "vendor_cc_3a" => host.send(&[0xCC, 0x3A], 0, 2),
        "register_weight0" => host.read_register(0x2E80_0048, 0),
        "register_042e" => host.read_register(0x0000_042E, 0),
        "register_bad_handle" => host.read_register(0x2E90_2F48, 0),
        other => panic!("unknown message {other}"),
    }
    .unwrap()
}

fn same_as_python(r: &DdcReply, golden: &Value, what: &str) {
    assert_eq!(hex(&r.sent), golden["sent"].as_str().unwrap(), "{what}: sent");
    assert_eq!(r.ended, golden["ended"].as_str().unwrap(), "{what}: ended");
    assert_eq!(hex(&r.reply), golden["reply"].as_str().unwrap(), "{what}: reply");
    assert_eq!(r.hung_at.map(u64::from), golden["hung_at"].as_u64(), "{what}: hung_at");
}

#[test]
#[ignore = "boots 68 million instructions; run in release"]
fn the_stock_parser_answers_standard_and_vendor_messages() {
    let g = goldens();
    let (mut m, snap) = skip_unless!(at_main_loop());
    let get = send(&mut m, &snap, &[], "get_vcp_10");
    assert_eq!(hex(get.data()), "020010000064004b");
    let version = send(&mut m, &snap, &[], "vendor_cc_3a");
    assert_eq!(version.data(), b"1.1.1\0");
    for what in ["get_vcp_10", "get_vcp_12", "get_vcp_60", "get_vcp_df", "set_vcp_10_30", "vendor_cc_3a"] {
        let r = send(&mut m, &snap, &[], what);
        eprintln!("ddc {what}: {} {}", r.ended, hex(&r.reply));
        same_as_python(&r, &g["messages"][what], what);
    }
}

#[test]
#[ignore = "boots 68 million instructions; run in release"]
fn a_vendor_register_read_gets_the_pipe_base_added_to_its_handle() {
    let g = goldens();
    let (mut m, snap) = skip_unless!(at_main_loop());
    // Local-dimming weight0 is XC 2E:48 and holds 92 after boot.
    let good = send(&mut m, &snap, &[], "register_weight0");
    assert_eq!((good.ended.as_str(), good.data()), ("replied", &[92_u8][..]));
    // The handle form the firmware uses internally lands outside the register banks it uses.
    let bad = send(&mut m, &snap, &[], "register_bad_handle");
    assert_eq!((bad.ended.as_str(), bad.hung_at), ("hang", Some(0xA040_BC90)));
    for what in ["register_weight0", "register_042e", "register_bad_handle"] {
        let r = send(&mut m, &snap, &[], what);
        same_as_python(&r, &g["messages"][what], what);
    }
}

#[test]
#[ignore = "boots 68 million instructions; run in release"]
fn a_bank_can_be_declared_absent() {
    let g = goldens();
    let (mut m, snap) = skip_unless!(at_main_loop());
    m.restore(&snap).unwrap();
    let mut host = DdcHost::new(&mut m, &[0x102F]);
    let r = host.read_register(0x2E80_0048, 0).unwrap();
    assert_eq!(r.ended, "hang");
    assert!(!host.watchdog_touched());
    let want = &g["absent_102f"];
    assert_eq!(r.ended, want["ended"].as_str().unwrap());
    assert_eq!(r.hung_at.map(u64::from), want["hung_at"].as_u64());
    assert_eq!(host.watchdog_touched(), want["watchdog_touched"].as_bool().unwrap());
}

// -- the slave service routine ------------------------------------

const SERVICE: u32 = 0x20_FB89;

/// Python `ddcwire.drive_service_routine`: the service routine for one port with scripted status values and the register
/// accessors replaced by stubs; the events of each call (`"status"`, `"rx"`, `["tx", port, byte]`, `["xdata", at, byte]`,
/// `"bit3"`, `"bit45"`, plus the bit6 and bit7 reads).
fn drive_service_routine(m: &mut Machine, port: u32, statuses: &[u32]) -> Vec<Value> {
    use emu_aeon_exec::HookAction::Goto;
    let events: Rc<RefCell<Vec<Value>>> = Rc::default();
    let status = Rc::new(Cell::new(0_u32));
    let mut addresses = Vec::new();
    let mut stub = |m: &mut Machine, address: u32, name: &'static str, value: Option<Rc<Cell<u32>>>| {
        let events = Rc::clone(&events);
        addresses.push(address);
        m.cpu.add_hook(
            address,
            Box::new(move |c, _| {
                events.borrow_mut().push(Value::from(name));
                let back = c.r[9];
                c.return_from(value.as_ref().map_or(0, |v| v.get()));
                Ok(Goto(back))
            }),
        );
    };
    stub(m, 0x20_FA39, "status", Some(Rc::clone(&status)));
    stub(m, 0x20_FA94, "rx", None);
    stub(m, 0x20_F7F9, "bit6", None);
    stub(m, 0x20_F854, "bit7", None);
    stub(m, 0x20_F71B, "bit3", None);
    stub(m, 0x20_F78A, "bit45", None);
    for (address, name) in [(0x20_F983_u32, "tx"), (0x21_124C, "xdata")] {
        let events = Rc::clone(&events);
        addresses.push(address);
        m.cpu.add_hook(
            address,
            Box::new(move |c, _| {
                let (a, b) = if name == "tx" { (c.r[3], c.r[4] & 0xFF) } else { (c.r[3] & 0xFFFF, c.r[4] & 0xFF) };
                events.borrow_mut().push(serde_json::json!([name, a, b]));
                let back = c.r[9];
                c.return_from(0);
                Ok(Goto(back))
            }),
        );
    }
    let (saved, pc) = (m.cpu.r, m.cpu.pc);
    let mut out = Vec::new();
    for s in statuses {
        status.set(*s);
        events.borrow_mut().clear();
        m.cpu.r[1] = m.cpu.r[1].wrapping_sub(0x100);
        m.call(SERVICE, &[port], &[], 200_000).unwrap();
        m.cpu.r[1] = m.cpu.r[1].wrapping_add(0x100);
        out.push(Value::Array(events.borrow().clone()));
    }
    for address in addresses {
        m.cpu.remove_hook(address);
    }
    m.cpu.r = saved;
    m.cpu.pc = pc;
    out
}

#[test]
#[ignore = "needs the flash dump; boots the application"]
fn the_service_routine_feeds_no_byte_in_the_emulated_state() {
    let g = all_goldens();
    let (mut m, _) = skip_unless!(at_main_loop());
    let reply = DdcHost::new(&mut m, &[]).send(&[0xCC, 0x3A], 0, 2).unwrap();
    assert!(hex(&reply.reply).starts_with("86"));
    assert!(g["service"]["first_reply_prefix_86"].as_bool().unwrap());
    // every DDC port record of the emulated boot has the 0x20 flag: the reply builder (0x210 50f) then does not load the
    // 64-byte window
    let word = |m: &Machine, at: u32| u32::from_le_bytes(m.read_memory(at, 4).unwrap().try_into().unwrap());
    let flags: std::collections::BTreeSet<u64> = (0..4_u32)
        .map(|p| {
            let index = u32::from(m.read_memory(0x46_A31F + p, 1).unwrap()[0]);
            u64::from(word(&m, 0x3C_0000 - 0x10EC + index * 0x60 + 4))
        })
        .collect();
    let want: std::collections::BTreeSet<u64> =
        g["service"]["port_record_flags"].as_array().unwrap().iter().map(|v| v.as_u64().unwrap()).collect();
    assert_eq!(flags, want);
    assert_eq!(flags, std::collections::BTreeSet::from([0x20]));
    let events = drive_service_routine(&mut m, 0, &[0x10, 0x10]);
    let events = Value::Array(events);
    assert_eq!(events, g["service"]["events"], "events against Python");
    for call in events.as_array().unwrap() {
        assert!(call.as_array().unwrap().iter().all(Value::is_string), "no tx or xdata write: {call}");
    }
    assert_eq!(events[0], serde_json::json!(["status", "bit45", "bit3", "status"]));
}
