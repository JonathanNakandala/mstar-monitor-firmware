//! The 8051 fetching from flash while the chip is busy with an erase or a program: for a while every fetch returns
//! something else than the program (0xFF, 0x00 or noise; what the real chip and controller return is not known), then
//! the flash is back and the CPU goes on from wherever it is. The chip's real timing and any stall are not modelled.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod flash_pm_support;

use emu_testkit::skip_unless;
use flash_pm_support::pm::{KEY_BYTE, POWER_MODE, Pm, SUB_STATE, core_on, release, shared};
use flash_pm_support::*;
use std::collections::BTreeMap;

const TRIALS: u32 = 200;

/// Registers whose write can stop the AEON, move the program, touch the hub or command the flash controller.
fn dangerous(at: u16) -> Option<&'static str> {
    match at {
        0x38A => Some("38A AEON run bits"),
        0x393 => Some("393"),
        0x398 | 0x399 | 0x39D => Some("8051 reset"),
        0x42C | 0x42E => Some("hub and EEPROM-protect pins"),
        0x10F4..=0x10F9 => Some("code window"),
        0x9C0..=0x9DB => Some("flash controller"),
        _ => None,
    }
}

fn noise(seed: u64) -> Vec<u8> {
    let mut rng = seed | 1;
    (0..0x1_0000)
        .map(|_| {
            rng ^= rng >> 12;
            rng ^= rng << 25;
            rng ^= rng >> 27;
            (rng.wrapping_mul(0x2545_F491_4F6C_DD1D) >> 56) as u8
        })
        .collect()
}

fn healthy(pm: &mut Pm) -> bool {
    pm.run(3_000_000);
    release(&pm.x);
    let looping = pm.passes(2_000_000, 20) == 20;
    pm.set(0x442, 0xFB);
    pm.run(2_000_000);
    let key = pm.get(KEY_BYTE) == 1;
    release(&pm.x);
    pm.run(2_000_000);
    looping && key && pm.get(KEY_BYTE) == 0 && pm.get(SUB_STATE) == 3 && pm.get(POWER_MODE) == 0 && pm.dead.is_none()
}

#[test]
#[ignore = "1,800 runs of the 8051 program with a busy flash; needs the dump"]
fn the_8051_while_the_flash_is_busy() {
    let stock = skip_unless!(stock_holed());
    for (fill, name) in [(0_u8, "0xFF"), (1, "0x00"), (2, "noise")] {
        for window in [300_u64, 30_000, 120_000] {
            let (mut fine, mut died) = (0, 0);
            let mut touched: BTreeMap<&str, u32> = BTreeMap::new();
            for trial in 0..TRIALS {
                let x = shared();
                let mut pm = Pm::new(stock.image(), &x);
                pm.run(3_000_000 + u64::from(trial) * 997);
                pm.writes.borrow_mut().clear();
                pm.run(2_000_000);
                let usual: Vec<u16> = pm.writes.borrow().keys().copied().collect();
                pm.writes.borrow_mut().clear();
                let image = match fill {
                    0 => vec![0xFF; 0x1_0000],
                    1 => vec![0; 0x1_0000],
                    _ => noise(u64::from(trial) * 7919 + window),
                };
                let (mut busy, during) = core_on(vec![image.clone(), image], &x);
                (busy.pc, busy.iram, busy.sfr, busy.in_service) =
                    (pm.core.pc, pm.core.iram, pm.core.sfr, pm.core.in_service);
                let stopped = busy.run(window).is_err();
                (pm.core.pc, pm.core.iram, pm.core.sfr, pm.core.in_service) =
                    (busy.pc, busy.iram, busy.sfr, busy.in_service);
                pm.core.select_bank(busy.code().active());
                let ok = !stopped && healthy(&mut pm);
                fine += u32::from(ok);
                died += u32::from(stopped || pm.dead.is_some());
                let mut seen: Vec<&str> = during
                    .borrow()
                    .keys()
                    .chain(pm.writes.borrow().keys())
                    .filter(|a| !usual.contains(a))
                    .filter_map(|a| dangerous(*a))
                    .collect();
                seen.sort_unstable();
                seen.dedup();
                for s in seen {
                    *touched.entry(s).or_default() += 1;
                }
            }
            println!(
                "fill {name} for {window} instructions: healthy afterwards {fine}/{TRIALS}, core stopped {died}, trials writing {touched:?}"
            );
        }
    }
}
