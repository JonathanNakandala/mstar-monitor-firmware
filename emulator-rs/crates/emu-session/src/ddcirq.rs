//! The `ddc` op with `receiver: true`: the message goes in the way the hardware puts it in (the board's `ddc` event:
//! receive FIFO, status registers, interrupt), so the firmware's own receiver decides whether it is a message at all, and
//! fills in what it fills in for a real one (the input source behind the port). Offline: the emulator's machine only.

use crate::loaded::Loaded;
use crate::proto::Failure;
use emu_devices::ddc::request;
use emu_machine::events::ReplyTap;
use emu_machine::{DdcMap, DdcReply};

/// The event that describes the receiver (the Dell profile has one, for DDC port 0).
const EVENT: &str = "ddc_get_vcp_10";
/// Recorded as `ended` when the receiver or the main loop did not hand the message to the parser.
const NOT_TAKEN: &str = "the main loop did not take the message";

impl Loaded {
    pub(crate) fn deliver_irq(
        &mut self,
        payload: &[u8],
        frame: Option<&[u8]>,
        port: u32,
        passes: u32,
    ) -> Result<DdcReply, Failure> {
        if port != 0 {
            return Err(Failure::bad("receiver: the event is DDC port 0 only"));
        }
        let map = DdcMap::for_run(self.m.board()).map_err(Failure::bad)?;
        let frame = match frame {
            Some(f) => f.to_vec(),
            None => request(payload).map_err(|e| Failure::bad(e.to_string()))?,
        };
        self.run_to_main_loop()?;
        let tap = ReplyTap::install(&mut self.m, &map, port);
        let mut run = self.m.post_ddc_frame(EVENT, &frame);
        for _ in 0..passes {
            if run.is_err() {
                break;
            }
            run = self.m.run_until(&[map.main_loop], map.pass_limit).map(|_| ());
        }
        let (parsed, replies) = (tap.parsed(), tap.replies());
        tap.remove(&mut self.m);
        self.hooks.reinstall(&mut self.m, &self.ring);
        self.look();
        run.map_err(|e| self.fault(&e))?;
        let reply = replies.last().cloned().unwrap_or_default();
        let ended = if parsed == 0 {
            NOT_TAKEN
        } else if reply.is_empty() {
            "no reply"
        } else {
            "replied"
        };
        Ok(DdcReply { sent: frame, ended: ended.to_owned(), reply, hung_at: None, tx: Vec::new() })
    }
}
