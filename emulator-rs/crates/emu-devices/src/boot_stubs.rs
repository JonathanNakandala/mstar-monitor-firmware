//! Board-scoped stubs that let a sibling family's application get past a boot-time wait.
//!
//! Every stub here is a canned answer derived from what the APPLICATION's own code sends and checks, never from the
//! partition the board names (its bytes are not opened, see `docs/`). Each is enabled by a `boot-stub` entry in a
//! board profile's `devices` list and is tagged [I] (inferred from the application side only) there:
//!
//! * `mailbox-hello` (formerly `r2-status-mailbox`; the call trace: a mailbox hello, not a Secure R2 exchange): the
//!   application's request/response mailbox on register bank 0x1033, offsets 0xc0..0xf1
//!   (byte addresses 0xa0206780..0xa02067e1). A request is class (0xc2), command (0xc3), parameter count (0xc4), the
//!   doorbell 0xc0 = 1. The reply is read back as: ready flag 0xc1, frame count 0xc6, current frame 0xc7 (waits for
//!   acked + 1), last-frame length 0xc9, then the bytes at 0xd0..0xef; the application acknowledges each frame by
//!   writing 0xc8 and clears 0xc1 at the end. Only the commands in the table are answered; any other request gets no
//!   reply (the application then times out, as it does with nothing attached).
//! * `dram-low-zero`: a null-pointer read at DRAM address 0 reads zeros ([`seed_low_dram`]).

use emu_bus::SharedRam;
use emu_bus::rules::{RegisterRule, RuleCtx, exact};
use emu_core::EmuResult;

/// Byte address of mailbox register index `idx` of bank 0x1033 (the application's 16-bit register numbering: even
/// indices are the low byte of a pair, odd ones the high byte).
const fn reg(idx: u32) -> u32 {
    0xA000_0000 + 2 * (0x10_3300 + idx) - (idx & 1)
}

const DOORBELL: u32 = reg(0xc0);
const READY: u32 = reg(0xc1);
const CLASS: u32 = reg(0xc2);
const COMMAND: u32 = reg(0xc3);
const FRAMES: u32 = reg(0xc6);
const FRAME_NO: u32 = reg(0xc7);
const ACK: u32 = reg(0xc8);
const LAST_LEN: u32 = reg(0xc9);
const DATA_FIRST: u32 = 0xd0;
const FRAME_BYTES: usize = 32;
const ERROR_FLAG: u32 = reg(0xf1);

/// The mailbox hello of the `010f` handshake: class 0x70, command 0xff. The application reads four reply bytes and
/// returns early (skipping a bit-banged I2C download) only when they form the big-endian word it compares against:
/// `0x29` in the KTC build (`sfeqi r7,0x29` in `0x23d575`), `0x20` in the GP27U build (`sfeqi r7,0x20` in `0x23cc5c`)
/// [I: from those comparisons only; what the value means is not claimed]. The call trace showed this is not a Secure R2
/// exchange. The board's `model` names it: `mailbox-hello:0x29` (the old name `r2-status-mailbox:` is still parsed).
const POLL: (u8, u8) = (0x70, 0xff);

/// The application-side responder of the 0x1033 mailbox (see the module doc).
#[derive(Debug, Default)]
pub struct MailboxHello {
    class: u8,
    command: u8,
    status: u8,
    reply: Option<[u8; 4]>,
    acked: u8,
    /// Requests that matched no table row, in arrival order (for tests and reports).
    pub unanswered: Vec<(u8, u8)>,
}

impl MailboxHello {
    /// A responder whose status poll answers the big-endian word `status`.
    #[must_use]
    pub fn new(status: u8) -> Self {
        Self { status, ..Self::default() }
    }

    fn frames(&self) -> u8 {
        self.reply.map_or(0, |r| u8::try_from(r.len().div_ceil(FRAME_BYTES)).unwrap_or(u8::MAX))
    }

    fn last_len(&self) -> u8 {
        self.reply.map_or(0, |r| u8::try_from((r.len().saturating_sub(1)) % FRAME_BYTES + 1).unwrap_or(0))
    }

    fn data_byte(&self, k: usize) -> u8 {
        let at = usize::from(self.acked) * FRAME_BYTES + k;
        self.reply.and_then(|r| r.get(at).copied()).unwrap_or(0)
    }
}

impl RegisterRule for MailboxHello {
    fn name(&self) -> &'static str {
        "mailbox-hello"
    }

    fn special(&self) -> Vec<u32> {
        let mut v = vec![DOORBELL, READY, CLASS, COMMAND, FRAMES, FRAME_NO, ACK, LAST_LEN, ERROR_FLAG];
        v.extend((0..FRAME_BYTES as u32).map(|k| reg(DATA_FIRST + k)));
        v
    }

    fn claims(&self) -> Option<Vec<(u32, u32)>> {
        exact(self.special())
    }

    fn read(&mut self, addr: u32, size: u32, _cx: &RuleCtx<'_>) -> EmuResult<Option<u32>> {
        if size != 1 {
            return Ok(None);
        }
        let ready = self.reply.is_some();
        Ok(match addr {
            DOORBELL | ERROR_FLAG => Some(0),
            READY => Some(u32::from(ready)),
            FRAMES => Some(u32::from(self.frames())),
            FRAME_NO => Some(if ready { u32::from(self.acked.saturating_add(1).min(self.frames())) } else { 0 }),
            LAST_LEN => Some(u32::from(self.last_len())),
            ACK => Some(u32::from(self.acked)),
            CLASS => Some(u32::from(self.class)),
            COMMAND => Some(u32::from(self.command)),
            // Any other byte is not the mailbox's: leave it to the latch. (A catch-all 0 here shadowed every byte
            // register that was written and read back: an unbounded rule elsewhere sends all reads through the list.)
            a => (0..FRAME_BYTES).find(|k| reg(DATA_FIRST + *k as u32) == a).map(|k| u32::from(self.data_byte(k))),
        })
    }

    fn write(&mut self, addr: u32, size: u32, value: u32, _cx: &RuleCtx<'_>) -> EmuResult<()> {
        if size != 1 {
            return Ok(());
        }
        let byte = (value & 0xff) as u8;
        match addr {
            CLASS => self.class = byte,
            COMMAND => self.command = byte,
            ACK => self.acked = byte,
            READY if byte == 0 => self.reply = None,
            DOORBELL if byte != 0 => {
                self.acked = 0;
                self.reply = ((self.class, self.command) == POLL).then_some([0, 0, 0, self.status]);
                if self.reply.is_none() {
                    self.unanswered.push((self.class, self.command));
                }
            }
            _ => {}
        }
        Ok(())
    }
}

/// Zeroes the first `len` bytes of DRAM: the application's getter dereferences a global that nothing assigned (a null
/// pointer, then `+0x208` of what it finds there), which only works on hardware if address 0 reads as plain memory;
/// the emulator's untouched DRAM reads as the 0x5a poison. The hardware content of address 0 is unknown [U].
pub fn seed_low_dram(dram: &SharedRam, len: usize) {
    dram.with(|ram| {
        use emu_bus::Region;
        let _ = ram.write_block(0, &vec![0u8; len]);
    });
}

/// The register rule a board `devices` entry (`kind == "boot-stub"`) asks for, by its `model`.
#[must_use]
pub fn rule_for(model: &str) -> Option<Box<dyn RegisterRule>> {
    // `self-clear:0xADDR[,0xADDR...]:0xMASK`: start bits the firmware sets and polls until clear; the hardware
    // finishes at once, so they read 0 (the KTC and GP27U LUT ports, bit 7 of byte +0xf9 of each port).
    if let Some(rest) = model.strip_prefix("self-clear:") {
        let (addrs, mask) = rest.split_once(":0x")?;
        let addrs: Option<Vec<u32>> =
            addrs.split(',').map(|a| u32::from_str_radix(a.strip_prefix("0x")?, 16).ok()).collect();
        let mask = u32::from_str_radix(mask, 16).ok()?;
        return Some(Box::new(emu_bus::rules::SelfClearStart::with(&addrs?, mask)));
    }
    // `r2-status-mailbox:` is the pre-name, kept as a deprecated alias.
    let status = model.strip_prefix("mailbox-hello:0x").or_else(|| model.strip_prefix("r2-status-mailbox:0x"))?;
    let status = u8::from_str_radix(status, 16).ok()?;
    Some(Box::new(MailboxHello::new(status)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_bus::XcLatch;

    fn ask(m: &mut MailboxHello, class: u8, cmd: u8) {
        let latch = XcLatch::new();
        let cx = RuleCtx { latch: &latch, phase: "app" };
        for (a, v) in [(CLASS, class), (COMMAND, cmd), (DOORBELL, 1)] {
            m.write(a, 1, u32::from(v), &cx).unwrap();
        }
    }

    fn rd(m: &mut MailboxHello, a: u32) -> u32 {
        let latch = XcLatch::new();
        m.read(a, 1, &RuleCtx { latch: &latch, phase: "app" }).unwrap().unwrap()
    }

    #[test]
    fn register_addresses_match_the_trace() {
        assert_eq!((DOORBELL, READY, CLASS, COMMAND), (0xA020_6780, 0xA020_6781, 0xA020_6784, 0xA020_6785));
        assert_eq!(
            (FRAMES, FRAME_NO, ACK, LAST_LEN, ERROR_FLAG),
            (0xA020_678C, 0xA020_678D, 0xA020_6790, 0xA020_6791, 0xA020_67E1)
        );
    }

    #[test]
    fn the_status_poll_gets_the_word_the_application_checks() {
        let mut m = MailboxHello::new(0x29);
        assert_eq!(rd(&mut m, READY), 0);
        ask(&mut m, 0x70, 0xff);
        assert_eq!((rd(&mut m, READY), rd(&mut m, FRAMES), rd(&mut m, LAST_LEN), rd(&mut m, FRAME_NO)), (1, 1, 4, 1));
        let bytes: Vec<u32> = (0..4).map(|k| rd(&mut m, reg(DATA_FIRST + k))).collect();
        assert_eq!(bytes, [0, 0, 0, 0x29]);
        let latch = XcLatch::new();
        m.write(READY, 1, 0, &RuleCtx { latch: &latch, phase: "app" }).unwrap();
        assert_eq!(rd(&mut m, READY), 0);
        assert_eq!(rd(&mut m, DOORBELL), 0);
    }

    #[test]
    fn a_self_clear_model_lists_addresses_and_a_mask() {
        let r = rule_for("self-clear:0xa0205ff9,0xa02057f9:0x80").unwrap();
        let latch = XcLatch::new();
        let cx = RuleCtx { latch: &latch, phase: "app" };
        assert_eq!(
            (r.name(), r.clear_mask(0xA020_5FF9, 1, &cx), r.clear_mask(0xA020_57F9, 1, &cx)),
            ("self-clear-start", 0x80, 0x80)
        );
        assert_eq!(r.clear_mask(0xA020_5FF8, 1, &cx), 0);
        for bad in ["self-clear:0x1", "self-clear:zz:0x80", "self-clear:0x1:0xzz"] {
            assert!(rule_for(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn the_new_and_the_deprecated_stub_names_both_parse() {
        for model in ["mailbox-hello:0x29", "r2-status-mailbox:0x29"] {
            assert_eq!(rule_for(model).map(|r| r.name()), Some("mailbox-hello"));
        }
        assert!(rule_for("something-else:0x29").is_none());
    }

    #[test]
    fn an_unknown_request_gets_no_reply_and_is_recorded() {
        let mut m = MailboxHello::new(0x29);
        ask(&mut m, 0x20, 0x14);
        assert_eq!((rd(&mut m, READY), m.unanswered.clone()), (0, vec![(0x20, 0x14)]));
    }

    #[test]
    fn a_byte_outside_the_mailbox_is_not_answered() {
        // The stub once answered 0 for every byte read, hiding the latched value of unrelated registers.
        let mut m = MailboxHello::new(0x29);
        let latch = XcLatch::new();
        let cx = RuleCtx { latch: &latch, phase: "app" };
        assert_eq!(m.read(0xA020_5E41, 1, &cx).unwrap(), None);
        assert_eq!(m.read(reg(0xf1), 1, &cx).unwrap(), Some(0));
    }
}
