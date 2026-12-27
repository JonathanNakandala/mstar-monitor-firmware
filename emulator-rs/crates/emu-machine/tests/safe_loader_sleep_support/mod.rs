//! Sleep and wake around the start-up loader: boot with a wake cause the standby CPU posted, live one session and
//! put it to sleep.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use crate::safe_loader_support::*;
use emu_aeon_exec::HookAction;
use emu_machine::events::Schedule;
use emu_machine::{DdcHost, Session};
use serde_json::json;

/// The routine that hands over to the standby CPU and never returns.
pub const STANDBY_FN: u32 = 0x0021_1372;
/// Reached only after stage 2's CRC compare succeeded.
pub const CRC_PASSED: u32 = 0x0100_28E8;
pub const WAKE_CAUSE_RAM: u32 = 0x0046_A46C;
pub const POWER_REQ: u32 = 0x0046_BAE0;
pub const UI: u32 = 0x0046_E088;
/// Pointer to the settings copy, and one byte per DDC channel with the input it belongs to.
pub const SETTINGS_PTR: u32 = 0x003B_FD70;
pub const CHANNEL_INPUT: u32 = 0x0046_A31F;
/// EEPROM byte with the "was on" bit.
pub const C3B: usize = 0x0C3B;

/// What the standby CPU left in the mailbox when it released the main CPU (`None`: cold power, nothing posted).
#[derive(Clone, Copy, Debug)]
pub struct Wake {
    pub cause: Option<u8>,
}

impl Wake {
    pub fn cold() -> Self {
        Self { cause: None }
    }
    pub fn by(cause: u8) -> Self {
        Self { cause: Some(cause) }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Booted {
    pub crc: bool,
    pub patcher: bool,
    pub cause_read: u8,
    /// The application went to the standby routine before its main loop.
    pub off_in_boot: bool,
}

/// Power or wake: from the reset vector, through the CRC, the patcher and on to the main loop.
pub fn wake(mon: &Monitor, how: Wake) -> (Run, Booted) {
    let mut crc = false;
    let mut patcher = false;
    let mut run = mon.power_on_learning(CRC_PASSED, |m| {
        if let Some(c) = how.cause {
            // Registers 0x10181E (= 2: a cause was posted) and 0x103380..3, as the standby CPU writes them; answered at
            // the application's register read (0x242402).
            m.cpu.add_hook(
                0x24_2402,
                Box::new(move |cpu, _| {
                    let value = match cpu.r[3] {
                        0x10_181E => 2,
                        0x10_3380 => u32::from(c),
                        0x10_3381..=0x10_3383 => 0,
                        _ => return Ok(HookAction::Run),
                    };
                    let back = cpu.r[9];
                    cpu.return_from(value);
                    Ok(HookAction::Goto(back))
                }),
            );
        }
    });
    crc |= run.m.cpu.pc == CRC_PASSED;
    // Stock never runs the padding the patcher lives in.
    run.m.run_until(&[PATCHER, MAIN, STANDBY_FN], 900_000_000).unwrap();
    patcher |= run.m.cpu.pc == PATCHER;
    if patcher {
        run.m.run_until(&[MAIN, STANDBY_FN], 900_000_000).unwrap();
    }
    let off_in_boot = run.m.cpu.pc == STANDBY_FN;
    let cause_read = run.m.read_memory(WAKE_CAUSE_RAM, 1).unwrap()[0];
    (run, Booted { crc, patcher, cause_read, off_in_boot })
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum How {
    /// A source all along, then the power key.
    PowerKey,
    /// A source all along, then VCP D6 = n.
    Ddc(u16, u32),
    /// The source goes away (host asleep, DPMS).
    Unplug,
    /// There never is a source.
    NoSource,
    /// A source and nothing else: the session is cut (mains pulled) at the end.
    Cut,
}

/// How a session ended.
#[derive(Clone, Copy, Debug)]
pub struct Ended {
    /// Ticks from the first main loop pass to the standby routine; `None`: it did not get there.
    pub standby_at: Option<u32>,
    pub req: u8,
    pub phase: u32,
    pub calls: u32,
    pub record: [u8; 6],
    pub c3b: u8,
}

pub fn record_of(run: &Run) -> [u8; 6] {
    run.m.eeprom_data().unwrap()[RECORD..][..6].try_into().unwrap()
}

/// Runs from the main loop. At `at` ticks `how` happens; then up to `limit` ticks in all.
pub fn live(run: &mut Run, how: How, at: u32, limit: u32) -> Ended {
    live_with(run, how, at, limit, false)
}

/// With `hop` the idle stretches are skipped by moving the tick word (the loader's timers), with real passes around the
/// load, the healthy call and the event.
pub fn live_with(run: &mut Run, how: How, at: u32, limit: u32, hop: bool) -> Ended {
    let at = u64::from(at);
    let mut events: Vec<(u64, &str)> = Vec::new();
    if how != How::NoSource {
        events.push((0, "source_plug_dp1"));
    }
    match how {
        How::PowerKey => events.extend([(at, "key_press_power"), (at + 600, "key_release_all")]),
        How::Unplug => events.push((at, "source_unplug_dp1")),
        _ => {}
    }
    let list: Vec<_> = events.iter().map(|(t, e)| json!({"at": {"ticks": t}, "event": e})).collect();
    let text = json!({"schema": "emu.events/1", "events": list}).to_string();
    let m = &mut run.m;
    let schedule = Schedule::parse(&text, &m.board().id, &m.board().events).unwrap();
    m.attach_events(&schedule).unwrap();
    let mut s = Session::attach(m, false).unwrap();
    let limit = if how == How::Cut { at as u32 } else { limit };
    let mut sent = false;
    loop {
        let t = s.elapsed(m).unwrap();
        if t >= limit || !s.standby_calls().is_empty() {
            break;
        }
        if hop {
            let at = u32::try_from(at).unwrap();
            if (10_000..30_300).contains(&t) && at > 36_000 {
                m.advance(30_300 - t).unwrap();
            } else if t > 31_000 && t + 3_000 < at {
                m.advance(at - 2_000 - t).unwrap();
            }
        }
        if let How::Ddc(v, port) = how
            && !sent
            && u64::from(t) >= at
        {
            // The send drives the main loop itself; the standby hook may end it.
            // The message comes from the input in use. The application compares the byte of the receiving channel with the
            // settings' current-input byte; the injected message does not set it, so set it here.
            let ptr = u32::from_le_bytes(m.read_memory(SETTINGS_PTR, 4).unwrap().try_into().unwrap());
            let index = u32::from(m.read_memory(ptr + 0xC57, 1).unwrap()[0]);
            let input = m.read_memory(ptr + 0xC58 + index, 1).unwrap()[0];
            m.write_memory(CHANNEL_INPUT + port, &[input]).unwrap();
            let r = DdcHost::new(m, &[]).set_vcp(0xD6, v, port).unwrap();
            assert_eq!(r.ended, "replied", "D6={v}");
            sent = true;
            continue;
        }
        if !s.pass(m).unwrap() {
            break;
        }
    }
    let standby_at = s.standby_calls().first().copied();
    s.close(m);
    let req = m.read_memory(POWER_REQ, 1).unwrap()[0];
    Ended {
        standby_at,
        req,
        phase: run.phase(),
        calls: run.calls(),
        record: record_of(run),
        c3b: run.m.eeprom_data().unwrap()[C3B],
    }
}
