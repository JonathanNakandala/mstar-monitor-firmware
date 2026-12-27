//! One booted machine, its snapshot, the message helpers and the verdict log.

use ddc_validate::frame::build_request;
use ddc_validate::msg::check_reply;
use ddc_validate::report::hex;
use emu_core::{Addr, Width};
use emu_machine::{DdcHost, DdcMap, Machine};

/// A Get VCP answer.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Value {
    pub(crate) result: u8,
    pub(crate) max: u16,
    pub(crate) current: u16,
}

pub(crate) struct Session {
    machine: Machine,
    pub(crate) map: DdcMap,
    base: Vec<u8>,
    /// Replies seen, and the first one that broke a framing rule.
    replies: usize,
    bad_replies: usize,
    first_bad: String,
    /// Replies that held data (the null message holds none).
    pub(crate) with_data: usize,
    /// Every line of the table so far.
    pub(crate) log: Vec<Line>,
}

/// One line of the table.
#[derive(Clone, Debug)]
pub(crate) struct Line {
    pub(crate) check: String,
    pub(crate) verdict: &'static str,
    pub(crate) detail: String,
    /// False for a remark that is no check.
    pub(crate) counted: bool,
}

/// A value for the table: the number, or `no answer`.
pub(crate) fn shown(value: Option<u16>) -> String {
    value.map_or_else(|| "no answer".into(), |v| v.to_string())
}

/// The receiver buffer contents (`LEN data CK`) of a well-formed request.
pub(crate) fn frame(payload: &[u8]) -> Vec<u8> {
    build_request(payload).split_off(2)
}

impl Session {
    pub(crate) fn new(mut machine: Machine, map: DdcMap, pokes: &[(u32, u32)]) -> Result<Self, String> {
        for (address, byte) in pokes {
            machine.map.write(Addr::new(*address), Width::Byte, *byte).map_err(|e| e.to_string())?;
        }
        let base = machine.snapshot();
        Ok(Self {
            machine,
            map,
            base,
            replies: 0,
            bad_replies: 0,
            first_bad: String::new(),
            with_data: 0,
            log: Vec::new(),
        })
    }

    /// Back to the booted state.
    pub(crate) fn reset(&mut self) -> Result<(), String> {
        self.machine.restore(&self.base).map_err(|e| e.to_string())
    }

    pub(crate) fn peek(&mut self, address: u32) -> Result<u8, String> {
        self.machine.map.read(Addr::new(address), Width::Byte).map(|v| v as u8).map_err(|e| e.to_string())
    }

    pub(crate) fn poke(&mut self, address: u32, byte: u8) -> Result<(), String> {
        self.machine.map.write(Addr::new(address), Width::Byte, u32::from(byte)).map_err(|e| e.to_string())
    }

    /// Sends raw receiver-buffer bytes to `port`; the reply's data (empty for the null message), or `None` if nothing
    /// came back.
    pub(crate) fn raw(&mut self, message: &[u8], port: u32) -> Result<Option<Vec<u8>>, String> {
        let r = DdcHost::with_map(&mut self.machine, &[], self.map.clone())
            .send_frame(message, message, port, 2)
            .map_err(|e| e.to_string())?;
        if r.ended != "replied" && r.ended != "no reply" {
            self.remark("run", &format!("{}: {}", hex(message), r.ended));
        }
        if r.ended != "replied" || r.reply.is_empty() {
            return Ok(None);
        }
        self.replies += 1;
        self.with_data += usize::from(!r.data().is_empty());
        let findings = check_reply(&r.reply, None).1;
        if let Some(f) = findings.iter().find(|f| matches!(f.rule, "checksum" | "length-flag" | "length-mismatch")) {
            self.bad_replies += 1;
            if self.first_bad.is_empty() {
                self.first_bad = format!("{} -> {}: {f}", hex(message), hex(&r.reply));
            }
        }
        Ok(Some(r.data().to_vec()))
    }

    pub(crate) fn send(&mut self, payload: &[u8]) -> Result<Option<Vec<u8>>, String> {
        self.raw(&frame(payload), 0)
    }

    pub(crate) fn parse_get(code: u8, data: Option<&[u8]>) -> Option<Value> {
        match data? {
            [2, result, c, _, mh, ml, ch, cl] if *c == code => Some(Value {
                result: *result,
                max: u16::from_be_bytes([*mh, *ml]),
                current: u16::from_be_bytes([*ch, *cl]),
            }),
            _ => None,
        }
    }

    pub(crate) fn get(&mut self, code: u8) -> Result<Option<Value>, String> {
        let d = self.send(&[1, code])?;
        Ok(Self::parse_get(code, d.as_deref()))
    }

    /// The current value if the code is supported.
    pub(crate) fn current(&mut self, code: u8) -> Result<Option<u16>, String> {
        Ok(self.get(code)?.filter(|v| v.result == 0).map(|v| v.current))
    }

    pub(crate) fn set(&mut self, code: u8, value: u16) -> Result<(), String> {
        let [hi, lo] = value.to_be_bytes();
        self.send(&[3, code, hi, lo]).map(drop)
    }

    fn line(&mut self, check: &str, verdict: &'static str, detail: &str, counted: bool) {
        self.log.push(Line { check: check.to_owned(), verdict, detail: detail.to_owned(), counted });
    }

    pub(crate) fn verdict(&mut self, check: &str, verdict: &'static str, detail: &str) {
        self.line(check, verdict, detail, true);
    }

    /// A line that is no check and is not counted.
    pub(crate) fn remark(&mut self, check: &str, detail: &str) {
        self.line(check, "NOTE", detail, false);
    }

    pub(crate) fn judge(&mut self, check: &str, ok: bool, detail: &str) {
        self.verdict(check, if ok { "PASS" } else { "FAIL" }, detail);
    }

    /// For behaviour the standard leaves open or that the harness cannot judge: never a failure.
    pub(crate) fn soft(&mut self, check: &str, ok: bool, detail: &str) {
        self.verdict(check, if ok { "PASS" } else { "NOTE" }, detail);
    }

    /// The last check, over all replies.
    pub(crate) fn finish(&mut self) {
        let (n, bad, first) = (self.replies, self.bad_replies, self.first_bad.clone());
        self.judge("reply-framing", bad == 0 && n > 0, &format!("{n} replies, {bad} with bad length/checksum {first}"));
    }
}

#[cfg(test)]
mod tests {
    use super::shown;

    #[test]
    fn values_are_shown_as_a_reader_expects() {
        assert_eq!((shown(Some(30)), shown(None)), ("30".into(), "no answer".into()));
    }
}
