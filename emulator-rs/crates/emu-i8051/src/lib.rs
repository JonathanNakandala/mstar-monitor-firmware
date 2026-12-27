//! 8051 PM CPU core. Independent of the AEON crates: it shares only `emu-core`
//! and `emu-bus` (its XDATA is an [`emu_bus::Bus`], so devices can be mapped into it).
//!
//! What is modelled, and what is taken over from the reference emulator [C]:
//!
//! * the full MCS-51 instruction set, one file per group (`data_move`, `arith`, `logic`, `branch`, `bit`); `0xA5` is
//!   undefined and stops the run with [`emu_core::EmuError::UnknownInstruction`];
//! * 256 bytes of internal RAM, 128 SFR bytes (all plain latches except that `SP` starts at 7), register banks via
//!   `PSW` bits 3..4, PSW flags `CY`, `AC`, `OV`;
//! * banked code images (Keil bank switching): a write to the XDATA bank register selects the image;
//! * timers 0 and 1 and the four interrupt sources of the Python model, delivered every 16 instructions (time is
//!   counted in instructions, not machine cycles) with a single service level (`RETI` leaves it).
//!
//! Where it differs from silicon, on purpose, because the reference emulator does: the `PSW.P` parity bit is not maintained
//! unless [`Cpu8051::set_hardware_parity`] is switched on; there is no interrupt priority. Serial is a separate opt-in model (`Cpu8051::enable_serial`; two UARTs, timing, queues, capture, interrupts); until it is enabled `SCON`/`SBUF` are plain latches and nothing raises a serial interrupt.
//!
//! [`Cpu8051::run`] counts instructions; [`Cpu8051::step`] executes exactly one and does not tick the timers.

// The internal RAM is `[u8; 256]` and the SFR file `[u8; 128]` indexed by a masked byte, so indexing cannot fail.
#![allow(clippy::indexing_slicing)]

mod access;
mod arith;
mod bit;
mod branch;
mod code;
mod cpu;
mod data_move;
mod hooks;
mod logic;
mod operand;
pub mod pm;
pub mod pm_scenarios;
mod regs;
mod serial;
mod serial_api;
mod serial_dev;
mod serial_rebaud;
mod serial_sink;
mod serial_timing;
pub mod stub;
mod timers;

pub mod alu;

pub use access::{AccessLog, XdataUse};
pub use code::CodeBanks;
pub use cpu::{Cpu8051, RunEnd, Snapshot};
pub use hooks::{SfrDevice, XdataObserver};
pub use regs::{ACC, B, DPH, DPL, IE, P2, PSW, SP, TCON, TH0, TH1, TL0, TL1, TMOD};
pub use serial::{Channel, Port, RxByte, SerialConfig, SerialState, TxRecord, UartPeer};
pub use serial_api::{UART0_VECTOR, UART1_VECTOR};
pub use serial_sink::ByteSink;
