//! The external front-end chip the monitor PM 8051 talks to over its second UART, as a byte-level model: frame
//! parser, answer table, frame log. No CPU types here; `emu-machine` adapts it to the PM core's UART peer.
//!
//! Frame ([C] from the PM code `0x7761`, [C by run] on the PM's own sender): `[len_hi, len_lo, seq,
//! class, command, header, payload.., checksum]`; `len` counts every byte of the frame (payload + 7) and the checksum
//! is the two's complement of the sum of all the bytes before it, so the sum of the whole frame is 0 mod 256.
//!
//! Behaviour is exactly what the evidence shows and nothing else: a frame whose class and command have an entry in the
//! answer table is answered with the mirror frame (same sequence, class, command and header, the entry's payload and a
//! correct checksum) [C by run: the PM's receiver accepts it with status `0x10`; a changed class byte gives `0x50`];
//! every other frame gets no reply and is counted ([`FrontEnd::unanswered`]). A frame with a wrong checksum or length
//! is dropped silently and counted separately [I: the chip's behaviour on a corrupt frame was never observed].
//! Tests can script further replies with [`FrontEnd::script`].

use crate::codec::{Reader, Writer};
use emu_core::EmuResult;

/// Bytes of a frame without payload: length (2), sequence, class, command, header, checksum.
pub const MIN_FRAME: usize = 7;
/// Longest frame accepted (a bound against a runaway length field, not a measured limit [I]).
pub const MAX_FRAME: usize = 0x400;

/// The two's-complement checksum of `bytes` (the value that makes the whole frame sum to 0).
#[must_use]
pub fn checksum(bytes: &[u8]) -> u8 {
    bytes.iter().fold(0u8, |a, b| a.wrapping_add(*b)).wrapping_neg()
}

/// A complete, checksummed frame of `payload` for the given fields.
#[must_use]
pub fn encode(seq: u8, class: u8, command: u8, header: u8, payload: &[u8]) -> Vec<u8> {
    let total = u16::try_from(payload.len() + MIN_FRAME).unwrap_or(u16::MAX);
    let mut out = vec![(total >> 8) as u8, total as u8, seq, class, command, header];
    out.extend_from_slice(payload);
    out.push(checksum(&out));
    out
}

/// One parsed frame.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Frame {
    /// Sequence number.
    pub seq: u8,
    /// Class.
    pub class: u8,
    /// Command.
    pub command: u8,
    /// Header byte.
    pub header: u8,
    /// Payload.
    pub payload: Vec<u8>,
}

/// Why the parser dropped bytes.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum FrameError {
    /// The length field was below [`MIN_FRAME`] or above [`MAX_FRAME`]; the two length bytes were dropped.
    BadLength(usize),
    /// The frame was complete and its sum was not 0; the frame is dropped.
    BadChecksum(Vec<u8>),
}

/// Assembles bytes into frames, one byte at a time.
#[derive(Clone, Debug, Default)]
pub struct FrameParser {
    buf: Vec<u8>,
}

impl FrameParser {
    /// An empty parser.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// Bytes of an incomplete frame held so far.
    #[must_use]
    pub fn pending(&self) -> &[u8] {
        &self.buf
    }

    /// Feeds one byte; returns a frame (or why it was dropped) when this byte completes one.
    pub fn push(&mut self, byte: u8) -> Option<Result<Frame, FrameError>> {
        self.buf.push(byte);
        let (hi, lo) = (self.buf.first().copied()?, self.buf.get(1).copied()?);
        let total = usize::from(hi) << 8 | usize::from(lo);
        if !(MIN_FRAME..=MAX_FRAME).contains(&total) {
            self.buf.clear();
            return Some(Err(FrameError::BadLength(total)));
        }
        if self.buf.len() < total {
            return None;
        }
        let bytes = std::mem::take(&mut self.buf);
        if checksum(bytes.get(..total - 1)?) != *bytes.last()? {
            return Some(Err(FrameError::BadChecksum(bytes)));
        }
        let at = |i: usize| bytes.get(i).copied().unwrap_or(0);
        Some(Ok(Frame {
            seq: at(2),
            class: at(3),
            command: at(4),
            header: at(5),
            payload: bytes.get(6..total - 1).unwrap_or_default().to_vec(),
        }))
    }
}

/// One row of the answer table: the front end answers `class`/`command` with `payload`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Answer {
    /// Class it answers.
    pub class: u8,
    /// Command it answers.
    pub command: u8,
    /// Reply payload (the board's identity word for the hello).
    pub payload: Vec<u8>,
}

/// What the front end saw.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Logged {
    /// The frame.
    pub frame: Frame,
    /// A reply was sent.
    pub answered: bool,
}

/// The front-end model.
#[derive(Clone, Debug, Default)]
pub struct FrontEnd {
    parser: FrameParser,
    table: Vec<Answer>,
    scripted: Vec<Answer>,
    log: Vec<Logged>,
    bad_checksum: u32,
    bad_length: u32,
}

impl FrontEnd {
    /// A front end with the given answer table (from the board profile).
    #[must_use]
    pub fn new(table: Vec<Answer>) -> Self {
        Self { table, ..Self::default() }
    }

    /// Adds a scripted reply for `class`/`command` (tests; it wins over the table; the latest script wins).
    pub fn script(&mut self, class: u8, command: u8, payload: &[u8]) {
        self.scripted.push(Answer { class, command, payload: payload.to_vec() });
    }

    /// Feeds a byte the PM sent; returns the bytes to send back (empty unless this byte completed an answered frame).
    pub fn on_byte(&mut self, byte: u8) -> Vec<u8> {
        match self.parser.push(byte) {
            None => Vec::new(),
            Some(Err(FrameError::BadLength(_))) => {
                self.bad_length += 1;
                Vec::new()
            }
            Some(Err(FrameError::BadChecksum(_))) => {
                self.bad_checksum += 1;
                Vec::new()
            }
            Some(Ok(frame)) => {
                let hit = self
                    .scripted
                    .iter()
                    .rev()
                    .chain(self.table.iter())
                    .find(|a| (a.class, a.command) == (frame.class, frame.command));
                let reply = hit.map(|a| encode(frame.seq, frame.class, frame.command, frame.header, &a.payload));
                self.log.push(Logged { frame, answered: reply.is_some() });
                reply.unwrap_or_default()
            }
        }
    }

    /// Frames received without an answer (class/command not in the table).
    #[must_use]
    pub fn unanswered(&self) -> usize {
        self.log.iter().filter(|l| !l.answered).count()
    }

    /// Every valid frame received, oldest first.
    #[must_use]
    pub fn frames(&self) -> &[Logged] {
        &self.log
    }

    /// Frames dropped for a wrong checksum.
    #[must_use]
    pub fn bad_checksums(&self) -> u32 {
        self.bad_checksum
    }

    /// Length fields dropped for being out of range.
    #[must_use]
    pub fn bad_lengths(&self) -> u32 {
        self.bad_length
    }

    /// The run state (not the table or the scripts, which are build configuration) for a snapshot.
    pub fn encode_state(&self, w: &mut Writer) {
        w.bytes(&self.parser.buf).u32(self.bad_checksum).u32(self.bad_length);
        w.u32(u32::try_from(self.log.len()).unwrap_or(u32::MAX));
        for l in &self.log {
            let f = &l.frame;
            w.bool(l.answered).u8(f.seq).u8(f.class).u8(f.command).u8(f.header).bytes(&f.payload);
        }
    }

    /// Puts back what [`FrontEnd::encode_state`] wrote.
    ///
    /// # Errors
    /// `InvalidImage` for a truncated state.
    pub fn decode_state(&mut self, r: &mut Reader<'_>) -> EmuResult<()> {
        self.parser.buf = r.bytes()?.to_vec();
        (self.bad_checksum, self.bad_length) = (r.u32()?, r.u32()?);
        self.log.clear();
        for _ in 0..r.u32()? {
            let answered = r.bool()?;
            let (seq, class, command, header) = (r.u8()?, r.u8()?, r.u8()?, r.u8()?);
            let payload = r.bytes()?.to_vec();
            self.log.push(Logged { frame: Frame { seq, class, command, header, payload }, answered });
        }
        Ok(())
    }
}
