//! What still runs, and what the loader listens to, in states that do not boot; and a torn 8051 sector.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod flash_pm_support;

use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use emu_i8051::stub;
use emu_machine::{DELL_ID, DdcHost, Machine, ScratchFlash, embedded};
use emu_testkit::skip_unless;
use flash_pm_support::pm::{Pm, health, release, shared};
use flash_pm_support::system::{Ap, MAIN, System};
use flash_pm_support::*;
use std::collections::{BTreeMap, BTreeSet};

#[test]
#[ignore = "seventeen boots of a torn descriptor sector with both processors; needs the dump"]
fn a_torn_descriptor_sector_page_by_page() {
    let stock = skip_unless!(stock_holed());
    let want = health(stock.image());
    for pages in 0..=16_u32 {
        let image = erased(&stock, DESCRIPTOR + 0x100 * pages, 0x1000 - 0x100 * pages);
        let probes = health(image.image());
        let mut s = System::power_on(&image);
        let ap = s.ap.clone();
        let key = ap == Ap::MainLoop && {
            s.passes(300);
            s.power_key_reaches_application()
        };
        println!("pages written {pages:2}: ap {ap:?} key {key} 8051 probes pass {} {probes:?}", probes == want);
    }
}

#[test]
#[ignore = "boots images with 8051 code missing and asks the application over DDC/CI; needs the dump"]
fn the_application_without_a_working_8051() {
    let stock = skip_unless!(stock_holed());
    for (what, image) in [
        ("stock", stock.clone()),
        ("8051 bank 0 erased from 0x11000", erased(&stock, 0x1_1000, 0xF000)),
        ("8051 bank 1 erased", erased(&stock, 0x2_0000, 0x1_0000)),
        ("descriptor page only", erased(&stock, DESCRIPTOR + 0x100, 0xF00)),
    ] {
        let mut s = System::power_on(&image);
        s.passes(300);
        let (hub, enable) = (s.x.borrow()[0x42C], s.x.borrow()[0x42E]);
        s.machine.run_until(&[MAIN], 600_000_000).unwrap();
        let reply = DdcHost::new(&mut s.machine, &[]).send(&[1, 0x10], 0, 4).unwrap();
        println!(
            "{what}: ap {:?}; 42c={hub:#04x} 42e={enable:#04x}; Get VCP 10 {} {:02x?}",
            s.ap, reply.ended, reply.reply
        );
    }
}

/// One register that reads a chosen value and ignores writes.
struct Forced(u32, u32);

impl MmioPort for Forced {
    fn owns(&self, addr: u32) -> bool {
        addr == self.0
    }
    fn read(&mut self, _addr: u32, _size: u32) -> EmuResult<u32> {
        Ok(self.1)
    }
    fn write(&mut self, _addr: u32, _size: u32, _value: u32) -> EmuResult<()> {
        Ok(())
    }
}

/// Runs a damaged image from reset for a while, long enough to be deep in the CRC loop.
fn loader(image: &ScratchFlash, forced: Option<(u32, u32)>) -> (String, Machine) {
    let mut m = Machine::from_board(image.image(), embedded(DELL_ID).unwrap()).unwrap();
    if let Some((at, value)) = forced {
        m.add_port(Box::new(Forced(at, value)));
    }
    m.set_register_log(true);
    let end = match m.run_until(&[MAIN], 80_000_000) {
        Ok(_) => "main loop".to_owned(),
        Err(EmuError::CrcLoop(_)) => "crc loop".to_owned(),
        Err(e) => e.to_string(),
    };
    (end, m)
}

#[test]
#[ignore = "a boot per register value the loader reads; needs the dump"]
fn nothing_the_loader_reads_leads_out_of_the_crc_loop() {
    let stock = skip_unless!(stock_holed());
    let mut damaged = stock.clone();
    damaged.flip(CRC_WORD).unwrap();
    let (end, m) = loader(&damaged, None);
    let log = m.register_log();
    println!("damaged image: {end}, {} instructions", m.cpu.icount);
    for (at, u) in &log {
        println!(
            "  reg {at:#010x} reads {} writes {} first pc {:#x} first icount {}",
            u.reads, u.writes, u.first_pc, u.first_icount
        );
    }
    let usual: BTreeSet<u32> = log.keys().copied().collect();
    let mut ends: BTreeMap<(String, bool), u32> = BTreeMap::new();
    for (&at, u) in log.iter().filter(|(_, u)| u.reads > 0) {
        for value in [0, 0xFFFF_FFFF, 0x5555_5555, 0xAAAA_AAAA] {
            let (end, m) = loader(&damaged, Some((at, value)));
            let new: Vec<u32> = m.register_log().keys().copied().filter(|a| !usual.contains(a)).collect();
            if end != "crc loop" || !new.is_empty() {
                println!("  forced {at:#010x}={value:#x} (first pc {:#x}): {end}; new registers {new:x?}", u.first_pc);
            }
            *ends.entry((end, new.is_empty())).or_default() += 1;
        }
    }
    println!("outcomes (end, no new register): {ends:?}");
}

fn interesting(at: u16) -> bool {
    matches!(at, 0x38A | 0x393 | 0x398 | 0x399 | 0x39D | 0x42C | 0x42E | 0x10F4..=0x10F9 | 0x181E | 0x3380..=0x338F | 0x9C0..=0x9DB)
}

fn report(pm: &Pm) -> String {
    let w: Vec<String> = pm
        .writes
        .borrow()
        .iter()
        .filter(|(a, _)| interesting(**a))
        .map(|(a, (n, v))| format!("{a:x}:{v:02x}x{n}"))
        .collect();
    format!(
        "pc {:#06x} dead {:?} 5535={} 5536={} writes [{}]",
        pm.core.pc,
        pm.dead,
        pm.get(0x5535),
        pm.get(0x5536),
        w.join(" ")
    )
}

#[test]
#[ignore = "the 8051 with no application: stub only, a live window switch, and a running program; needs the dump"]
fn the_8051_when_the_aeon_never_starts_the_application() {
    let stock = skip_unless!(stock_holed());
    // A: the window is taken at reset only, so the 8051 stays in the stub.
    let parked = stub::run(stock.image(), 1000).unwrap();
    println!("stub: parked at {:#x}; writes {:x?}", parked.parked_at, parked.xdata_writes);
    // B: the window moves under the parked CPU the moment stage 1 writes it.
    let x = shared();
    for (a, v) in &parked.xdata_writes {
        x.borrow_mut()[usize::from(*a)] = *v;
    }
    let mut pm = Pm::new(stock.image(), &x);
    pm.core.pc = parked.parked_at as u16;
    for (a, v) in &parked.direct_writes {
        if *a >= 0x80 {
            pm.core.sfr[usize::from(*a - 0x80)] = *v;
        }
    }
    pm.run(20_000_000);
    println!("window switched live: {} loop passes {}", report(&pm), pm.passes(2_000_000, 20));
    // C: the program already runs.
    every_button_level(&stock);
}

/// No application ever posts anything: every level of the power pin and two button ladders, then power held.
fn every_button_level(stock: &ScratchFlash) {
    // C: the program already runs (no application ever posts anything): every button level, held.
    let x = shared();
    let mut pm = Pm::new(stock.image(), &x);
    pm.run(3_000_000);
    println!("program from reset: {}", report(&pm));
    let ddc: Vec<String> = pm
        .writes
        .borrow()
        .keys()
        .filter(|a| matches!(**a, 0x1100..=0x12FF | 0x3E00..=0x3EFF))
        .map(|a| format!("{a:x}"))
        .collect();
    println!("DDC and port registers written from reset: {ddc:?}");
    pm.writes.borrow_mut().clear();
    pm.run(10_000_000);
    let idle: BTreeSet<(u16, u8)> = pm.writes.borrow().iter().map(|(a, (_, v))| (*a, *v)).collect();
    let mut keys = BTreeSet::new();
    let mut news: BTreeSet<(u16, u8)> = BTreeSet::new();
    let levels = [0x3FF_u16, 0x300, 0x280, 0x200, 0x180, 0x100, 0x80, 0];
    for power in [0xFF_u8, 0xFB] {
        for first in levels {
            for second in levels {
                pm.writes.borrow_mut().clear();
                pm.set(0x442, power);
                for (low, v) in [(0x3A20, first), (0x3A22, second)] {
                    pm.set(low, v as u8);
                    pm.set(low + 1, (v >> 8) as u8);
                }
                pm.run(5_000_000);
                keys.insert(pm.get(0x5F80));
                news.extend(
                    pm.writes
                        .borrow()
                        .iter()
                        .map(|(a, (_, v))| (*a, *v))
                        .filter(|w| !idle.contains(w) && interesting(w.0)),
                );
                release(&x);
                pm.run(1_000_000);
            }
        }
    }
    pm.set(0x442, 0xFB);
    pm.writes.borrow_mut().clear();
    pm.run(300_000_000);
    println!(
        "128 button states, then power held 300 s: key bytes {keys:x?}; new pin or reset writes {news:x?}; after the long hold {}",
        report(&pm)
    );
}
