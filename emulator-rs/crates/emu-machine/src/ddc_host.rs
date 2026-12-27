//! DDC/CI commands through the stock code: the request is put into the message buffer the
//! interrupt-level receiver would have filled, the port's state is set to "complete", and the stock main loop does the
//! rest (parser, reply builder). A vendor register read lets the host choose the register; a bank the firmware was never
//! seen to use never completes the access (`BusHang`, reported as `ended == "hang"`). Only that case is a hang: any other
//! register missing from the table ends the run with the emulator's own "unknown register" text (a table gap).

use crate::ddc_map::DdcMap;
use crate::machine::Machine;
use emu_aeon_exec::HookAction;
use emu_bus::{Access, RegisterFile};
use emu_core::{Addr, EmuError, EmuResult, Width};
use emu_devices::ddc::{bank_of, register_address, request};
use std::cell::RefCell;
use std::collections::BTreeSet;
use std::rc::Rc;

/// The watchdog's register bank (`MStar` timer and watchdog registers, `0xa0006000`).
pub(crate) const WATCHDOG_BANK: u32 = 0x30;
const BASE: u32 = 0xa000_0000;

/// What a message got back.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Reply {
    /// The payload sent.
    pub sent: Vec<u8>,
    /// `replied`, `no reply`, `hang`, `the main loop did not take the message`, or the emulator's error text.
    pub ended: String,
    /// Length byte, data and checksum (the 0x6E source byte is not in it).
    pub reply: Vec<u8>,
    /// For a hang: the register address a load never completed at.
    pub hung_at: Option<u32>,
    /// Every `(register, value)` call of the map's `tx_write` routine during the run (empty without one).
    pub tx: Vec<(u32, u32)>,
}

impl Reply {
    /// The reply without its length byte and checksum.
    #[must_use]
    pub fn data(&self) -> &[u8] {
        self.reply.get(1..self.reply.len().saturating_sub(1)).unwrap_or(&[])
    }
}

/// Sends messages to a machine that is at the top of the main loop.
pub struct DdcHost<'a> {
    machine: &'a mut Machine,
    clocked: Rc<BTreeSet<u32>>,
    map: DdcMap,
    /// The message being sent names a register itself (vendor CC A8).
    host_chooses: bool,
}

#[derive(Default)]
struct Seen {
    parsed: usize,
    replies: Vec<Vec<u8>>,
    tx: Vec<(u32, u32)>,
    added: Vec<u32>,
}

impl<'a> DdcHost<'a> {
    /// A host for `machine`; `absent` banks are taken as not clocked even if the firmware was seen to use them.
    #[must_use]
    pub fn new(machine: &'a mut Machine, absent: &[u32]) -> Self {
        Self::with_map(machine, absent, DdcMap::default())
    }

    /// As [`DdcHost::new`] for a firmware whose receiver sits elsewhere.
    #[must_use]
    pub fn with_map(machine: &'a mut Machine, absent: &[u32], map: DdcMap) -> Self {
        let clocked =
            machine.regs.borrow().strict().table().addresses().map(bank_of).filter(|b| !absent.contains(b)).collect();
        Self { machine, clocked: Rc::new(clocked), map, host_chooses: false }
    }

    fn hooks(&mut self, buffer: u32, seen: &Rc<RefCell<Seen>>) {
        let s = Rc::clone(seen);
        self.machine.cpu.add_hook(
            self.map.parser,
            Box::new(move |_, _| {
                s.borrow_mut().parsed += 1;
                Ok(HookAction::Run)
            }),
        );
        if let Some(at) = self.map.checksummed {
            let s = Rc::clone(seen);
            self.machine.cpu.add_hook(
                at,
                Box::new(move |_, mem| {
                    s.borrow_mut().replies.push(crate::events::read_frame(mem, buffer)?);
                    Ok(HookAction::Run)
                }),
            );
        }
        if let Some(at) = self.map.tx_write {
            let s = Rc::clone(seen);
            self.machine.cpu.add_hook(
                at,
                Box::new(move |c, _| {
                    s.borrow_mut().tx.push((c.r[3], c.r[4]));
                    Ok(HookAction::Run)
                }),
            );
        }
        let Some(at) = self.map.register_read else { return };
        let host_chooses = self.host_chooses;
        let (s, clocked, regs) = (Rc::clone(seen), Rc::clone(&self.clocked), Rc::clone(&self.machine.regs));
        self.machine.cpu.add_hook(
            at,
            Box::new(move |c, _| {
                let Some(address) = register_address(c.r[3]) else { return Ok(HookAction::Run) };
                if !clocked.contains(&bank_of(address)) {
                    // Only a register the host named (CC A8) is modelled as the monitor's bus hang. A read the firmware
                    // makes by itself runs on: a register missing from the table then stops as what it is.
                    return if host_chooses { Err(EmuError::BusHang(Addr::new(address))) } else { Ok(HookAction::Run) };
                }
                if host_chooses {
                    host_chose(&regs, &s, address);
                }
                Ok(HookAction::Run)
            }),
        );
    }

    /// Sends one payload to `port` and runs the main loop `passes` times.
    ///
    /// # Errors
    /// A failed write of the message buffer; errors of the run itself are reported in [`Reply::ended`].
    pub fn send(&mut self, payload: &[u8], port: u32, passes: u32) -> EmuResult<Reply> {
        self.send_frame(&request(payload)?, payload, port, passes)
    }

    /// As [`DdcHost::send`] with the buffer contents (`LEN data CK`, no source byte) given as they are: for frames the
    /// receiver would not build (wrong checksum, wrong length flag, a declared length that disagrees with the bytes).
    /// `sent` is only what [`Reply::sent`] reports.
    ///
    /// # Errors
    /// As [`DdcHost::send`].
    pub fn send_frame(&mut self, message: &[u8], sent: &[u8], port: u32, passes: u32) -> EmuResult<Reply> {
        self.host_chooses = message.get(1..3) == Some(&[0xCC, 0xA8]);
        let map = self.map.clone();
        let buffer = map.buffers + port * map.buffer_size;
        for (i, b) in message.iter().enumerate() {
            self.machine.map.write(Addr::new(buffer + i as u32), Width::Byte, u32::from(*b))?;
        }
        self.machine.map.write(Addr::new(map.lengths + port), Width::Byte, message.len() as u32)?;
        self.machine.map.write(Addr::new(map.states + port), Width::Byte, u32::from(map.complete))?;
        let seen = Rc::new(RefCell::new(Seen::default()));
        self.hooks(buffer, &seen);
        let (mut ended, mut hung_at) = ("replied".to_owned(), None);
        // A direct call of the server routine answers once; calling it again would see the finished reply.
        for _ in 0..if map.server.is_some() { 1 } else { passes } {
            let pass = match map.server {
                Some(server) => self.machine.call(server, &[port], &[], map.pass_limit),
                None => self.machine.run_until(&[map.main_loop], map.pass_limit),
            };
            match pass {
                Ok(_) => {}
                Err(EmuError::BusHang(a)) => {
                    (ended, hung_at) = ("hang".to_owned(), Some(a.get()));
                    break;
                }
                Err(e) => {
                    ended = e.to_string();
                    break;
                }
            }
        }
        for address in [Some(map.parser), map.checksummed, map.tx_write, map.register_read].into_iter().flatten() {
            self.machine.cpu.remove_hook(address);
        }
        let mut regs = self.machine.regs.borrow_mut();
        for address in seen.borrow_mut().added.drain(..) {
            regs.strict_mut().table_mut().remove(address);
            regs.strict_mut().forget(address);
        }
        drop(regs);
        let seen = seen.borrow();
        if ended == "replied" && seen.parsed == 0 {
            "the main loop did not take the message".clone_into(&mut ended);
        } else if ended == "replied" && seen.replies.is_empty() && map.tx_write.is_none() {
            "no reply".clone_into(&mut ended);
        }
        let mut reply = seen.replies.last().cloned().unwrap_or_default();
        if map.tx_write.is_some() && reply.is_empty() {
            reply = tx_reply(&seen.tx, map.tx_register);
            if reply.is_empty() && ended == "replied" {
                "no reply".clone_into(&mut ended);
            }
        }
        Ok(Reply { sent: sent.to_vec(), ended, reply, hung_at, tx: seen.tx.clone() })
    }

    /// Whether the run touched the watchdog bank.
    #[must_use]
    pub fn watchdog_touched(&self) -> bool {
        self.machine.regs.borrow().strict().used().keys().any(|a| bank_of(*a) == WATCHDOG_BANK)
    }

    /// Vendor CC A8: one byte of the register window.
    ///
    /// # Errors
    /// As [`DdcHost::send`].
    pub fn read_register(&mut self, handle: u32, port: u32) -> EmuResult<Reply> {
        let mut payload = vec![0xCC, 0xA8];
        payload.extend_from_slice(&handle.to_be_bytes());
        self.send(&payload, port, 2)
    }

    /// Set VCP feature `code` to `value`.
    ///
    /// # Errors
    /// As [`DdcHost::send`].
    pub fn set_vcp(&mut self, code: u8, value: u16, port: u32) -> EmuResult<Reply> {
        let [hi, lo] = value.to_be_bytes();
        self.send(&[0x03, code, hi, lo], port, 2)
    }

    /// Get VCP feature `code`.
    ///
    /// # Errors
    /// As [`DdcHost::send`].
    pub fn get_vcp(&mut self, code: u8, port: u32) -> EmuResult<Reply> {
        self.send(&[0x01, code], port, 2)
    }
}

/// Reply bytes from the register-write calls: those aimed at `register` (low 16 bits), or all if it is 0.
fn tx_reply(tx: &[(u32, u32)], register: u32) -> Vec<u8> {
    tx.iter().filter(|(r, _)| register == 0 || r & 0xFFFF == register & 0xFFFF).map(|(_, v)| *v as u8).collect()
}

/// The host chose this register: a latch, and it must not stay in the assumption table.
fn host_chose(regs: &Rc<RefCell<RegisterFile>>, seen: &Rc<RefCell<Seen>>, address: u32) {
    let mut regs = regs.borrow_mut();
    let bank = BASE + bank_of(address) * 0x200;
    for (a, access) in [(address, "r"), (bank, "rw")] {
        if let Some(access) = Access::parse(access)
            && regs.strict_mut().table_mut().add_if_absent(a, access, "host")
        {
            seen.borrow_mut().added.push(a);
        }
    }
}
