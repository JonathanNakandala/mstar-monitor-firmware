//! The DDC send box (key X): type the bytes after the length byte in hex, Enter sends them to the emulated machine, up and
//! down go through what was sent, Escape closes. What is found here can be saved as a `ddc` step of an `emu test` scenario
//! (`docs/ddc_scenarios.md`). Emulator only: there is no device behind it.

use crate::app::{App, Flow};
use crate::input::Key;
use crate::sim::{Painter, Sim};

/// Sends kept and shown.
const HISTORY: usize = 8;
/// The most bytes of one message (the receive buffer is 64 bytes a port).
const MAX_BYTES: usize = 62;

/// The state of the box.
#[derive(Debug, Default)]
pub(crate) struct DdcBox {
    open: bool,
    input: String,
    /// `(bytes typed, what came back)`, oldest first.
    history: Vec<(String, String)>,
    /// How far back in the history up has gone.
    back: usize,
}

fn bytes(text: &str) -> Option<Vec<u8>> {
    if text.is_empty() || !text.len().is_multiple_of(2) {
        return None;
    }
    (0..text.len() / 2).map(|i| u8::from_str_radix(text.get(2 * i..2 * i + 2)?, 16).ok()).collect()
}

impl DdcBox {
    fn lines(&self) -> Vec<String> {
        let mut out = vec!["DDC SEND: HEX AFTER THE LENGTH BYTE, ENTER SENDS, ESC CLOSES".to_owned()];
        out.extend(self.history.iter().map(|(sent, got)| format!("{sent} - {got}").to_uppercase()));
        out.push(format!("SEND {}", self.input.to_uppercase()));
        out
    }

    fn recall(&mut self, older: bool) {
        self.back = if older { (self.back + 1).min(self.history.len()) } else { self.back.saturating_sub(1) };
        let from = self.history.len().checked_sub(self.back).filter(|_| self.back > 0);
        self.input = from.and_then(|i| self.history.get(i)).map(|h| h.0.clone()).unwrap_or_default();
    }
}

impl<S: Sim, P: Painter> App<S, P> {
    /// The open box takes every key; closed, X opens it. `None`: the key is not the box's.
    pub(crate) fn ddc_key(&mut self, k: Key) -> Option<Flow> {
        if !self.ddc.open {
            if k != Key::Char('x') {
                return None;
            }
            self.ddc.open = true;
            self.dirty = true;
            return Some(Flow::Continue);
        }
        match k {
            Key::Escape => self.ddc.open = false,
            Key::Char(c) if c.is_ascii_hexdigit() && self.ddc.input.len() < 2 * MAX_BYTES => self.ddc.input.push(c),
            Key::Backspace => {
                self.ddc.input.pop();
            }
            Key::Up => self.ddc.recall(true),
            Key::Down => self.ddc.recall(false),
            Key::Enter => self.ddc_send(),
            _ => {}
        }
        self.dirty = true;
        Some(Flow::Continue)
    }

    fn ddc_send(&mut self) {
        let Some(payload) = bytes(&self.ddc.input) else {
            self.say("DDC: AN EVEN NUMBER OF HEX DIGITS");
            return;
        };
        let got = self.sim.ddc(&payload).unwrap_or_else(|e| e);
        self.ddc.history.push((std::mem::take(&mut self.ddc.input), got));
        if self.ddc.history.len() > HISTORY {
            self.ddc.history.remove(0);
        }
        self.ddc.back = 0;
    }

    /// The box's lines while it is open.
    pub(crate) fn ddc_lines(&self) -> Option<Vec<String>> {
        self.ddc.open.then(|| self.ddc.lines())
    }
}
