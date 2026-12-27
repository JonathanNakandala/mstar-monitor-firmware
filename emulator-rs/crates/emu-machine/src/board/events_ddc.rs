//! The `ddc` effect of the `events` group: a DDC/CI message arriving on the monitor's DDC line, delivered the way
//! the hardware delivers it to the firmware: the message bytes appear in the receive FIFO the firmware reads through its
//! PM-bridge read routine, the port status and FIFO pointer registers read as they do when a message has arrived, and an
//! interrupt is raised (a pending bit in the interrupt-status SPR, and a bit in a second-level status register). The
//! delivery lasts for the one nested interrupt call; the firmware's own code then does the rest.
//!
//! Keys: `payload` (the DDC data after the length byte, as numbers), `source` (the byte the FIFO starts with, default
//! 0x51), `xdata_read` (the bridge read routine `(xdata address) -> byte`), `fifo_base` and `fifo_size`, `pointer`
//! (`{address, width}`: the register that reads `end | start << 8`), `registers` (a list of `{address, value, width}`
//! the firmware reads during the interrupt), `irq` (`{spr_bit, status: {address, value, width}}`) and `reads`.

use super::json::{Obj, Res, array, obj, only, opt_num, req, req_num};
use emu_devices::ddc::{MAX_PAYLOAD, request};
use serde_json::Value;

/// A register value held while the interrupt is delivered (little-endian bytes, as the register file lays them out).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RegValue {
    /// First byte address.
    pub address: u32,
    /// The value.
    pub value: u32,
    /// Bytes: 1, 2 or 4.
    pub width: u8,
}

/// One DDC message arrival (see the module docs).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DdcRx {
    /// The DDC data after the length byte (a VCP get is `01 code`).
    pub payload: Vec<u8>,
    /// First byte of the FIFO (the host address byte).
    pub source: u8,
    /// The firmware's bridge read routine `(xdata address) -> byte`, replaced while the interrupt runs.
    pub xdata_read: u32,
    /// XDATA address of the first FIFO byte.
    pub fifo_base: u32,
    /// FIFO bytes (the message must fit).
    pub fifo_size: u32,
    /// The pointer register: low byte the index of the last byte, high byte the index of the first.
    pub pointer: RegValue,
    /// Registers that read as these values during the interrupt.
    pub registers: Vec<RegValue>,
    /// The bit of the interrupt-status SPR (the first-level pending bit).
    pub spr_bit: u32,
    /// The second-level status register that holds the interrupt's pending bit.
    pub irq_status: RegValue,
}

fn reg(v: &Value, path: &str) -> Res<RegValue> {
    let o = obj(v, path)?;
    only(o, path, &["address", "value", "width"])?;
    let width = match req_num(o, "width", path)? {
        w @ (1 | 2 | 4) => w as u8,
        _ => return Err(format!("{path}.width: 1, 2 or 4 bytes")),
    };
    let value = req_num(o, "value", path)?;
    if width < 4 && value >> (8 * u32::from(width)) != 0 {
        return Err(format!("{path}.value: does not fit {width} byte(s)"));
    }
    Ok(RegValue { address: req_num(o, "address", path)?, value, width })
}

/// The payload as a list of byte numbers, checked to be framable.
pub(super) fn payload(o: &Obj, path: &str) -> Res<Vec<u8>> {
    let list = array(o, "payload", path)?;
    let mut out = Vec::new();
    for (i, v) in list.iter().enumerate() {
        let n = super::json::num(v, &format!("{path}.payload[{i}]"))?;
        out.push(u8::try_from(n).map_err(|_| format!("{path}.payload[{i}]: a byte (0 to 255)"))?);
    }
    if out.is_empty() || out.len() > MAX_PAYLOAD {
        return Err(format!("{path}.payload: 1 to {MAX_PAYLOAD} bytes"));
    }
    Ok(out)
}

/// Parses the keys of a `ddc` effect (`kind` and `reads` are handled by the caller).
pub(super) fn ddc_effect(o: &Obj, path: &str) -> Res<DdcRx> {
    only(
        o,
        path,
        &["kind", "payload", "source", "xdata_read", "fifo_base", "fifo_size", "pointer", "registers", "irq", "reads"],
    )?;
    let payload = payload(o, path)?;
    let source =
        opt_num(o, "source", path)?.map_or(Ok(0x51), |s| u8::try_from(s).map_err(|_| format!("{path}.source")))?;
    let fifo_size = req_num(o, "fifo_size", path)?;
    let frame = request(&payload).map_err(|e| format!("{path}.payload: {e}"))?;
    if fifo_size == 0 || fifo_size > 0x100 || frame.len() as u32 + 1 >= fifo_size {
        return Err(format!("{path}.fifo_size: 1 to 256 bytes, and more than the message ({} bytes)", frame.len() + 1));
    }
    let pointer = reg(req(o, "pointer", path)?, &format!("{path}.pointer"))?;
    if pointer.width != 2 {
        return Err(format!("{path}.pointer.width: 2 (low byte last index, high byte first index)"));
    }
    let mut registers = Vec::new();
    for (i, v) in array(o, "registers", path)?.iter().enumerate() {
        registers.push(reg(v, &format!("{path}.registers[{i}]"))?);
    }
    let irq_path = format!("{path}.irq");
    let irq = obj(req(o, "irq", path)?, &irq_path)?;
    only(irq, &irq_path, &["spr_bit", "status"])?;
    let spr_bit = req_num(irq, "spr_bit", &irq_path)?;
    if spr_bit > 31 {
        return Err(format!("{irq_path}.spr_bit: 0 to 31"));
    }
    let irq_status = reg(req(irq, "status", &irq_path)?, &format!("{irq_path}.status"))?;
    Ok(DdcRx {
        payload,
        source,
        xdata_read: req_num(o, "xdata_read", path)?,
        fifo_base: req_num(o, "fifo_base", path)?,
        fifo_size,
        pointer,
        registers,
        spr_bit,
        irq_status,
    })
}
