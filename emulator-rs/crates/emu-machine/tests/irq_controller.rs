//! The opt-in interrupt controller on a made-up board (a nop-sled flash whose interrupt vector is one hook). Default
//! tier, no firmware.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::HookAction;
use emu_aeon_exec::spr::SR;
use emu_core::{Addr, Width};
use emu_machine::{Board, Machine, registers_path};
use emu_testkit::repo_file;
use serde_json::{Value, json};
use std::cell::RefCell;
use std::rc::Rc;

const VECTOR: u32 = 0x30_0000;
/// Mask registers of sources 32..64 (FIQ) and 96..128 (IRQ), low halves.
const MASK_FIQ1: u32 = 0xA020_3298;
const MASK_IRQ1: u32 = 0xA020_32D8;
const STATUS_FIQ1: u32 = 0xA020_32B8;
const STATUS_IRQ1: u32 = 0xA020_32F8;

/// `(PICSR, FIQ status of 32..48, IRQ status of 96..112)` as the vector saw them.
type Seen = Rc<RefCell<Vec<(u32, u32, u32)>>>;

fn board() -> Board {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    let mut v: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    let irq = |action: &str| json!({"what": "x", "effects": [{"kind": "irq", "number": 110, "action": action, "reads": "test only"}]});
    v["events"] = json!({"status": "proposed", "events": {"on": irq("raise"), "off": irq("lower")}});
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

fn machine() -> Option<(Machine, Seen)> {
    registers_path()?;
    let mut m = Machine::from_board(&vec![0xABu8; 0x0100_0000], board()).unwrap();
    m.map.control().set_xip(false);
    m.cpu.sprs.set(SR, 3);
    m.cpu.sprs.set(0x4800, 0x0C);
    let seen = Seen::default();
    let s = Rc::clone(&seen);
    m.cpu.add_hook(
        VECTOR,
        Box::new(move |c, mem| {
            let fiq = mem.load(Addr::new(STATUS_FIQ1), Width::Half)?;
            let irq = mem.load(Addr::new(STATUS_IRQ1), Width::Half)?;
            s.borrow_mut().push((c.sprs.get(0x4802), fiq, irq));
            // The acknowledge of the FIQ dispatcher: write the status back, then 0.
            mem.store(Addr::new(STATUS_FIQ1), Width::Word, fiq)?;
            mem.store(Addr::new(STATUS_FIQ1), Width::Word, 0)?;
            Ok(HookAction::Goto(c.r[9]))
        }),
    );
    Some((m, seen))
}

fn unmask(m: &mut Machine, register: u32, bit: u32) {
    m.map.write(Addr::new(register), Width::Half, u32::from(!(1u16 << bit))).unwrap();
}

#[test]
fn nothing_is_installed_until_it_is_asked_for() {
    let Some((mut m, seen)) = machine() else { return };
    let before = m.snapshot();
    assert!(!m.irq_controller_enabled());
    m.lower_irq(110).unwrap();
    assert!(!m.irq_controller_enabled() && !m.irq_pending(110));
    assert_eq!(m.snapshot(), before);
    assert!(seen.borrow().is_empty());
}

#[test]
fn a_mask_never_written_or_set_holds_the_source_and_unmasking_delivers_it_at_a_tick() {
    let Some((mut m, seen)) = machine() else { return };
    assert!(m.irq_masked(110));
    m.raise_irq(110).unwrap();
    assert!(m.irq_pending(110) && seen.borrow().is_empty());
    unmask(&mut m, MASK_IRQ1, 14);
    assert!(!m.irq_masked(110) && m.irq_masked(128));
    m.step(5000).unwrap();
    // The tick itself (PICSR 0) and then the source: bit 3, the IRQ status bit 14.
    assert!(seen.borrow().contains(&(8, 0, 0x4000)), "{:x?}", seen.borrow());
    assert!(m.irq_pending(110), "IRQ sources are levels: only the source lowers them");
    m.lower_irq(110).unwrap();
    let n = seen.borrow().len();
    m.step(5000).unwrap();
    assert!(seen.borrow()[n..].iter().all(|s| s.0 == 0));
}

#[test]
fn a_fiq_source_is_acknowledged_by_the_status_write() {
    let Some((mut m, seen)) = machine() else { return };
    unmask(&mut m, MASK_FIQ1, 6);
    m.raise_irq(38).unwrap();
    assert_eq!(*seen.borrow(), [(4, 0x40, 0)]);
    assert!(!m.irq_pending(38));
    assert_eq!(m.cpu.sprs.get(0x4802), 0);
}

#[test]
fn closed_first_level_keeps_the_source_pending_and_bad_numbers_are_refused() {
    let Some((mut m, seen)) = machine() else { return };
    unmask(&mut m, MASK_IRQ1, 14);
    m.cpu.sprs.set(0x4800, 0x04);
    m.raise_irq(110).unwrap();
    m.cpu.sprs.set(0x4800, 0x0C);
    m.cpu.sprs.set(SR, 0);
    m.raise_irq(110).unwrap();
    assert!(seen.borrow().is_empty() && m.irq_pending(110));
    assert!(m.raise_irq(128).unwrap_err().to_string().contains("0 to 127"));
}

#[test]
fn irq_events_raise_and_lower_a_number() {
    let Some((mut m, seen)) = machine() else { return };
    unmask(&mut m, MASK_IRQ1, 14);
    m.post_event("on").unwrap();
    assert!(m.irq_controller_enabled() && m.irq_pending(110));
    assert_eq!(*seen.borrow(), [(8, 0, 0x4000)]);
    m.post_event("off").unwrap();
    assert!(!m.irq_pending(110));
}

#[test]
fn a_restore_clears_pending_sources() {
    let Some((mut m, _)) = machine() else { return };
    let s = m.snapshot();
    m.raise_irq(110).unwrap();
    m.restore(&s).unwrap();
    assert!(!m.irq_pending(110));
}
