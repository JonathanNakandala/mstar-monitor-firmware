//! Every first byte the MX25L12835F datasheet lists (`fwtool/chipcmds.py`, where the evidence is).

use std::collections::BTreeMap;

use Effect::{Erase as E, Mode as M, Program as P, Quiet as Q, State as S};

/// What a command can do to this monitor.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Effect {
    /// Changes nothing the tool depends on.
    Quiet,
    /// Programs flash.
    Program,
    /// Erases flash.
    Erase,
    /// Changes protection or other state.
    State,
    /// Changes the chip's mode.
    Mode,
}

impl Effect {
    /// The description used in refusal texts.
    #[must_use]
    pub fn text(self) -> &'static str {
        match self {
            Q => "reads, IDs, volatile or inert in SPI mode: changes nothing that fwtool depends on",
            P => "programs flash bytes",
            E => "erases flash",
            S => "changes protection or other state, some of it non-volatile or one-way",
            M => "changes the chip's mode (QPI, secured OTP, deep power-down): later commands do not work",
        }
    }
}

/// One listed command.
#[derive(Debug, Clone, Copy)]
pub struct Command {
    /// First byte.
    pub opcode: u8,
    /// Datasheet name.
    pub name: &'static str,
    /// Shortest total length at which the chip acts.
    pub low: u16,
    /// Longest, or `None` when it runs until CS# rises.
    pub high: Option<u16>,
    /// What it does.
    pub effect: Effect,
    /// Remark, or empty.
    pub note: &'static str,
}

const fn c(opcode: u8, name: &'static str, low: u16, high: u16, effect: Effect, note: &'static str) -> Command {
    Command { opcode, name, low, high: if high == 0 { None } else { Some(high) }, effect, note }
}

/// The command table. A `high` of 0 in the constructor means unbounded.
pub const COMMANDS: &[Command] = &[
    c(0x03, "READ", 4, 0, Q, ""),
    c(0x0B, "FAST READ", 5, 0, Q, ""),
    c(0xBB, "2READ", 4, 0, Q, ""),
    c(0x3B, "DREAD", 5, 0, Q, ""),
    c(0xEB, "4READ", 4, 0, Q, "needs QE; QE = 0 here"),
    c(0x6B, "QREAD", 5, 0, Q, ""),
    c(0x02, "PP", 5, 260, P, ""),
    c(0x38, "4PP", 5, 260, P, "quad input, only with QE = 1; QE = 0 here (SR read live)"),
    c(0x20, "SE 4 KB", 4, 4, E, ""),
    c(0x52, "BE32K", 4, 4, E, ""),
    c(0xD8, "BE 64 KB", 4, 4, E, ""),
    c(0x60, "CE", 1, 1, E, ""),
    c(0xC7, "CE", 1, 1, E, ""),
    c(0x06, "WREN", 1, 1, Q, "sets WEL: harmless alone"),
    c(0x04, "WRDI", 1, 1, Q, ""),
    c(0x05, "RDSR", 1, 0, Q, ""),
    c(0x15, "RDCR", 1, 0, Q, ""),
    c(0x01, "WRSR", 2, 3, S, "BP, QE, SRWD, DC, ODS, TB: non-volatile"),
    c(0x68, "WPSEL", 1, 1, S, "one-way OTP bit"),
    c(0x35, "EQIO", 1, 1, M, "enters QPI until power cycle or F5"),
    c(0xF5, "RSTQIO", 1, 1, Q, "QPI only: ignored in SPI mode"),
    c(0xB0, "PGM/ERS suspend", 1, 1, Q, "nothing is running when a command is sent"),
    c(0x30, "PGM/ERS resume", 1, 1, Q, ""),
    c(0xB9, "DP", 1, 1, M, "deep power-down: only RDP (AB) wakes it"),
    c(0xAB, "RDP / RES", 1, 0, Q, ""),
    c(0xC0, "SBL", 2, 2, Q, "volatile burst length: only 4READ wraps"),
    c(0x16, "RDFBR", 1, 0, Q, ""),
    c(0x17, "WRFBR", 5, 5, S, "fast boot register: changes how the chip starts"),
    c(0x18, "ESFBR", 1, 1, S, ""),
    c(0x9F, "RDID", 1, 0, Q, ""),
    c(0xAF, "QPIID", 1, 0, Q, "QPI only"),
    c(0x90, "REMS", 4, 0, Q, ""),
    c(0x5A, "RDSFDP", 5, 0, Q, ""),
    c(0xB1, "ENSO", 1, 1, M, "main array unavailable; programs go to the OTP"),
    c(0xC1, "EXSO", 1, 1, Q, "not in OTP mode unless ENSO came first"),
    c(0x2B, "RDSCUR", 1, 0, Q, ""),
    c(0x2F, "WRSCUR", 1, 1, S, "one-way lock-down"),
    c(0x7E, "GBLK", 1, 1, S, "WPSEL = 1 only"),
    c(0x98, "GBULK", 1, 1, S, "WPSEL = 1 only"),
    c(0x2C, "WRLR", 3, 3, S, "non-volatile lock register"),
    c(0x2D, "RDLR", 1, 0, Q, ""),
    c(0x28, "WRPASS", 9, 9, S, "one-time password"),
    c(0x27, "RDPASS", 1, 0, Q, ""),
    c(0x29, "PASSULK", 9, 9, S, ""),
    c(0xE3, "WRSPB", 5, 5, S, "non-volatile SPB, WPSEL = 1 only"),
    c(0xE4, "ESSPB", 1, 1, S, "non-volatile, WPSEL = 1 only"),
    c(0xE2, "RDSPB", 5, 0, Q, ""),
    c(0xA6, "SPBLK", 1, 1, S, "locks the SPBs until reset, WPSEL = 1 only"),
    c(0xA7, "RDSPBLK", 1, 0, Q, ""),
    c(0xE1, "WRDPB", 6, 6, S, "WPSEL = 1 only"),
    c(0xE0, "RDDPB", 5, 0, Q, ""),
    c(0x00, "NOP", 1, 1, Q, ""),
    c(0x66, "RSTEN", 1, 1, Q, ""),
    c(0x99, "RST", 1, 1, Q, "only after RSTEN, which fwtool never sends"),
];

/// Erase opcodes of other parts, not in this datasheet.
pub const UNLISTED_ERASE_ALIASES: &[(u8, &str)] = &[
    (0xD7, "sector erase (4 KB) on other makers' parts"),
    (
        0xDC,
        "64 KB block erase with a 4-byte address on larger parts: with a 256-byte program frame, \
the address would be a1 a0 d0 d1, which depends on the data",
    ),
];

/// Quiet opcodes that stay refused.
pub const KEPT_THOUGH_QUIET: &[(u8, &str)] = &[
    (0x99, "RST: quiet without RSTEN"),
    (0xA7, "RDSPBLK: a read"),
    (0xAB, "RDP/RES: releases deep power-down, a read of the electronic ID"),
    (0xC1, "EXSO: leaves a mode that is never entered"),
];

/// Opcodes from `from` up that must not be the top address byte of a program, with why.
#[must_use]
pub fn hazards(from: u16) -> BTreeMap<u8, String> {
    let mut found = BTreeMap::new();
    for command in COMMANDS {
        if u16::from(command.opcode) >= from && !matches!(command.effect, Q | P) {
            let note = if command.note.is_empty() { String::new() } else { format!(" ({})", command.note) };
            found.insert(command.opcode, format!("{}: {}{note}", command.name, command.effect.text()));
        }
    }
    for (table, tag) in [(UNLISTED_ERASE_ALIASES, "[unlisted]"), (KEPT_THOUGH_QUIET, "[quiet, kept]")] {
        for &(opcode, why) in table {
            if u16::from(opcode) >= from {
                found.insert(opcode, format!("{why} {tag}"));
            }
        }
    }
    found
}
