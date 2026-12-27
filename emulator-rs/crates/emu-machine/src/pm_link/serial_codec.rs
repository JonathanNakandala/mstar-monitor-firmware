//! Bytes of a `SerialState` for the PM link's snapshot footer.

use emu_core::{EmuError, EmuResult};
use emu_devices::codec::{Reader, Writer};
use emu_i8051::{Channel, Port, RxByte, SerialConfig, SerialState, TxRecord};

fn port(n: u8) -> EmuResult<Port> {
    match n {
        0 => Ok(Port::Uart0),
        1 => Ok(Port::Uart1),
        _ => Err(EmuError::InvalidImage("snapshot: pm link serial port".into())),
    }
}

pub(crate) fn encode(s: &SerialState) -> Vec<u8> {
    let mut w = Writer::new();
    let c = &s.config;
    w.u32(c.osc_hz).u32(c.clocks_per_instruction).bool(c.uart1).bool(c.drop_rx_on_ren);
    for ch in &s.channels {
        w.u32(ch.rx.len() as u32);
        for b in &ch.rx {
            w.u8(b.byte).bool(b.ninth).u64(b.not_before);
        }
        w.u8(ch.rx_reg).u64(ch.tx_free).bool(ch.ti_at.is_some()).u64(ch.ti_at.unwrap_or(0));
        w.u64(ch.rx_last).u64(ch.ren_since).u32(ch.tx.len() as u32);
        for t in &ch.tx {
            w.u8(t.port as u8).u8(t.byte).bool(t.ninth).u64(t.start).u64(t.done);
        }
    }
    w.finish()
}

pub(crate) fn decode(bytes: &[u8]) -> EmuResult<SerialState> {
    let mut r = Reader::new(bytes);
    let config = SerialConfig {
        osc_hz: r.u32()?,
        clocks_per_instruction: r.u32()?,
        uart1: r.bool()?,
        drop_rx_on_ren: r.bool()?,
    };
    let mut channels = [Channel::default(), Channel::default()];
    for ch in &mut channels {
        for _ in 0..r.u32()? {
            ch.rx.push_back(RxByte { byte: r.u8()?, ninth: r.bool()?, not_before: r.u64()? });
        }
        ch.rx_reg = r.u8()?;
        ch.tx_free = r.u64()?;
        let (has, at) = (r.bool()?, r.u64()?);
        ch.ti_at = has.then_some(at);
        (ch.rx_last, ch.ren_since) = (r.u64()?, r.u64()?);
        for _ in 0..r.u32()? {
            ch.tx.push(TxRecord {
                port: port(r.u8()?)?,
                byte: r.u8()?,
                ninth: r.bool()?,
                start: r.u64()?,
                done: r.u64()?,
            });
        }
    }
    r.done()?;
    Ok(SerialState { config, channels })
}
