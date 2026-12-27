//! The second controller of the start-up test: its message FIFOs and the machine that talks to it.

use super::*;

/// The receive FIFO served to the firmware, and what it wrote to the transmit FIFO.
#[derive(Default)]
pub(crate) struct Wire {
    pub(crate) rx: BTreeMap<u32, u8>,
    pub(crate) tx: BTreeMap<u32, u8>,
}

pub(crate) struct Companion {
    pub(crate) m: Machine,
    pub(crate) wire: Rc<RefCell<Wire>>,
    pub(crate) rx_base: u32,
    pub(crate) tx_base: u32,
    /// `(receive buffer, state byte)` of the port, for the boards without an interrupt model for it.
    pub(crate) poke: Option<(u32, u32)>,
    pub(crate) dispatched: Rc<Cell<u32>>,
    /// Values written to the request line, with the instruction count.
    pub(crate) line: Rc<RefCell<Vec<(u64, u32)>>>,
    /// While set, the reply routine is told that another port is its own.
    pub(crate) foreign: Rc<Cell<bool>>,
    /// While set, the dispatcher is told this panel type.
    pub(crate) panel_type: Rc<Cell<Option<u32>>>,
}

impl Companion {
    /// Boots `id` to its main loop with the hooks in place.
    pub(crate) fn boot(id: &str) -> Option<Self> {
        let d = data();
        let b = &d["boards"][id];
        let Some(image) = image(b) else {
            eprintln!("skip: no image for {id}");
            return None;
        };
        let mut board = embedded(id).unwrap();
        let mut events = embedded("lg-28mq780").unwrap().events;
        let mut def = events.events["ddc_get_vcp_10"].clone();
        let Effect::Ddc(rx) = &mut def.effects[0].effect else { panic!("not a ddc event") };
        rx.xdata_read = NOWHERE;
        for source in [0x50u8, 0x51] {
            let mut def = def.clone();
            let Effect::Ddc(rx) = &mut def.effects[0].effect else { unreachable!() };
            rx.source = source;
            events.events.insert(format!("mcu_{source:02x}"), def);
        }
        board.events = events;
        let mut m = Machine::from_board(&image, board).unwrap();

        let wire: Rc<RefCell<Wire>> = Rc::default();
        let (rx_base, tx_base) = (num(&b["rx_base"]), num(&b["tx_base"]));
        let poke = b.get("buffer").map(|a| (num(a), num(&b["state"])));
        let size = num(&d["fifo"]["size"]);
        let w = Rc::clone(&wire);
        m.cpu.add_hook(
            num(&b["bridge_read"]),
            Box::new(move |c, _| match w.borrow().rx.get(&c.r[3]) {
                Some(byte) => {
                    let back = c.r[9];
                    c.return_from(u32::from(*byte));
                    Ok(HookAction::Goto(back))
                }
                None => Ok(HookAction::Run),
            }),
        );
        let w = Rc::clone(&wire);
        m.cpu.add_hook(
            num(&b["bridge_write"]),
            Box::new(move |c, _| {
                if (tx_base..tx_base + size).contains(&c.r[3]) {
                    w.borrow_mut().tx.insert(c.r[3] - tx_base, c.r[4] as u8);
                }
                Ok(HookAction::Run)
            }),
        );
        let dispatched = Rc::new(Cell::new(0));
        let n = Rc::clone(&dispatched);
        m.cpu.add_hook(
            num(&b["dispatcher"]),
            Box::new(move |_, _| {
                n.set(n.get() + 1);
                Ok(HookAction::Run)
            }),
        );
        let line: Rc<RefCell<Vec<(u64, u32)>>> = Rc::default();
        if let Some(at) = b.get("request_line_write") {
            let l = Rc::clone(&line);
            m.cpu.add_hook(
                num(at),
                Box::new(move |c, _| {
                    l.borrow_mut().push((c.icount, c.r[3]));
                    Ok(HookAction::Run)
                }),
            );
        }
        let foreign = Rc::new(Cell::new(false));
        if let Some(at) = b.get("own_port_fn") {
            let f = Rc::clone(&foreign);
            let reply = num(&b["reply_fn"][0])..num(&b["reply_fn"][1]);
            m.cpu.add_hook(
                num(at),
                Box::new(move |c, _| {
                    if f.get() && reply.contains(&c.r[9]) {
                        let back = c.r[9];
                        c.return_from(1);
                        return Ok(HookAction::Goto(back));
                    }
                    Ok(HookAction::Run)
                }),
            );
        }

        let panel_type: Rc<Cell<Option<u32>>> = Rc::default();
        let t = Rc::clone(&panel_type);
        let code = num(&b["dispatcher_code"][0])..num(&b["dispatcher_code"][1]);
        m.cpu.add_hook(
            num(&b["panel_type_fn"]),
            Box::new(move |c, _| match t.get() {
                Some(kind) if code.contains(&c.r[9]) => {
                    let back = c.r[9];
                    c.return_from(kind);
                    Ok(HookAction::Goto(back))
                }
                _ => Ok(HookAction::Run),
            }),
        );

        let main_loop = m.main_loop().unwrap();
        m.run_until(&[main_loop], 600_000_000).unwrap();
        m.attach_events(&Schedule::default()).unwrap();
        Some(Self { m, wire, rx_base, tx_base, poke, dispatched, line, foreign, panel_type })
    }

    /// Sends one message (source byte first, no checksum) and returns the bytes left in the transmit FIFO.
    pub(crate) fn send(&mut self, message: &[u8]) -> Vec<u8> {
        let check = message.iter().fold(0x6e, |c, b| c ^ b);
        {
            let mut w = self.wire.borrow_mut();
            w.tx.clear();
            w.rx = (self.rx_base..).zip(message.iter().copied().chain([check])).collect();
        }
        assert_eq!(usize::from(message[1] & 0x7f), message.len() - 2, "length byte of {message:02x?}");
        match self.poke {
            Some((buffer, state)) => {
                let frame: Vec<u8> = message[1..].iter().copied().chain([check]).collect();
                self.m.write_memory(buffer, &frame).unwrap();
                self.m.write_memory(state, &[5]).unwrap();
            }
            None => self.m.post_ddc(&format!("mcu_{:02x}", message[0]), &message[2..]).unwrap(),
        }
        for _ in 0..100 {
            self.m.step(CHUNK).unwrap();
            if !self.wire.borrow().tx.is_empty() {
                break;
            }
        }
        self.m.step(CHUNK).unwrap();
        let w = self.wire.borrow();
        let reply: Vec<u8> = w.tx.values().copied().collect();
        // The FIFO is written from offset 0 without gaps.
        assert!(w.tx.keys().copied().eq(0..reply.len() as u32), "gaps at {:#x}: {:?}", self.tx_base, w.tx.keys());
        if let Some((_, state)) = self.poke {
            assert_ne!(self.m.read_memory(state, 1).unwrap()[0], 5, "the firmware did not take the message");
        }
        reply
    }
}
