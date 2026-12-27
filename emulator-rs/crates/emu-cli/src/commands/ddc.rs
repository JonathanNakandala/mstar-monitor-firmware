//! `emu ddc`: DDC/CI messages through the firmware's own main loop. Offline: the emulator's DDC host only.

use crate::cli::DdcArgs;
use crate::errors::usage;
use crate::exec::stop;
use crate::{load, record};
use emu_machine::{DdcHost, DdcMap, DdcReply};
use serde_json::Value;

/// The `EXAMPLES` handles of Python `ddc.py`.
const EXAMPLE_HANDLES: [u32; 3] = [0x2E80_0048, 0x0000_042E, 0x2E90_2F48];

/// One message to send.
enum Message {
    Raw(Vec<u8>),
    GetVcp(u8),
    Register(u32),
}

/// Runs the command.
pub fn run(a: &DdcArgs) -> anyhow::Result<u8> {
    let messages = messages(a)?;
    let mut m = load::machine(&a.image)?;
    let map = match &a.ddc_map {
        Some(path) => {
            let text =
                String::from_utf8(load::read_file(path)?).map_err(|e| usage(format!("{}: {e}", path.display())))?;
            DdcMap::from_json(&text).map_err(|e| usage(format!("{}: {e}", path.display())))?
        }
        // A board without a map used to get the Dell's addresses, and an empty reply; now it says what is missing.
        None => DdcMap::for_board(m.board())
            .map_err(|e| usage(e.to_string()))?
            .ok_or_else(|| usage(format!("{}; or give --ddc-map FILE", m.board().not_yet("DDC map", "ddc.json"))))?,
    };
    match map.boot_steps {
        Some(n) => m.step(n).map_err(|e| stop(&m, e))?,
        None => drop(m.run_until(&[map.main_loop], a.limit).map_err(|e| stop(&m, e))?),
    }
    if a.json {
        println!("{}", record::of_machine(&m, "ddc:start", true));
    }
    let snapshot = m.snapshot();
    for (n, message) in messages.iter().enumerate() {
        m.restore(&snapshot).map_err(|e| stop(&m, e))?;
        let reply = {
            let mut host = DdcHost::with_map(&mut m, &a.absent, map.clone());
            match message {
                Message::Raw(payload) => host.send(payload, a.port, a.passes),
                Message::GetVcp(code) => host.get_vcp(*code, a.port),
                Message::Register(handle) => host.read_register(*handle, a.port),
            }
        }
        .map_err(|e| stop(&m, e))?;
        report(&m, n, &reply, a.json, a.tx);
    }
    Ok(0)
}

fn report(m: &emu_machine::Machine, n: usize, reply: &DdcReply, json: bool, tx: bool) {
    if json {
        let mut value = record::of_machine(m, &format!("ddc:{n}"), true);
        if let Value::Object(map) = &mut value {
            map.insert("sent".into(), record::hex(&reply.sent).into());
            map.insert("ended".into(), reply.ended.clone().into());
            map.insert("reply".into(), record::hex(&reply.reply).into());
            map.insert("hung_at".into(), reply.hung_at.map_or(Value::Null, Into::into));
        }
        println!("{value}");
    } else {
        let digest = emu_machine::digest(&m.state_fields_with(true, true));
        let hung = reply.hung_at.map_or("-".to_owned(), |a| format!("{a:#010x}"));
        println!(
            "ddc:{n} sent {} ended {} reply {} hung_at {hung} pc {:#010x} icount {} digest {}",
            record::hex(&reply.sent),
            reply.ended,
            record::hex(&reply.reply),
            m.cpu.pc,
            m.cpu.icount,
            record::hex(&digest)
        );
        if tx {
            let calls: Vec<String> = reply.tx.iter().map(|(r, v)| format!("{r:x}:{v:x}")).collect();
            println!("ddc:{n} tx {}", calls.join(" "));
        }
    }
}

fn messages(a: &DdcArgs) -> anyhow::Result<Vec<Message>> {
    let mut out = Vec::new();
    if a.examples {
        out.push(Message::GetVcp(0x10));
        out.push(Message::Raw(vec![0xCC, 0x3A]));
        out.extend(EXAMPLE_HANDLES.iter().map(|h| Message::Register(*h)));
    }
    for text in &a.msg {
        out.push(Message::Raw(parse_hex(text)?));
    }
    if let Some(path) = &a.file {
        let text = String::from_utf8(load::read_file(path)?).map_err(|e| usage(format!("{}: {e}", path.display())))?;
        for line in text.lines().map(|l| l.split('#').next().unwrap_or("").trim()).filter(|l| !l.is_empty()) {
            out.push(Message::Raw(parse_hex(line)?));
        }
    }
    out.extend(a.get_vcp.iter().map(|c| Message::GetVcp(*c)));
    out.extend(a.read_register.iter().map(|h| Message::Register(*h)));
    if out.is_empty() {
        return Err(usage("give a message: --msg, --file, --get-vcp, --read-register or --examples"));
    }
    Ok(out)
}

/// Hex digits, spaces and `:` allowed between bytes.
fn parse_hex(text: &str) -> anyhow::Result<Vec<u8>> {
    let digits: String = text.chars().filter(|c| !c.is_whitespace() && *c != ':').collect();
    let bytes = (0..digits.len() / 2)
        .map(|i| digits.get(2 * i..2 * i + 2).and_then(|h| u8::from_str_radix(h, 16).ok()))
        .collect::<Option<Vec<u8>>>();
    match bytes {
        Some(b) if digits.len().is_multiple_of(2) && !b.is_empty() => Ok(b),
        _ => Err(usage(format!("{text:?} is not a hex payload (an even number of hex digits)"))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex_payloads() {
        assert_eq!(parse_hex("cc 3a").unwrap(), vec![0xCC, 0x3A]);
        assert_eq!(parse_hex("01:10").unwrap(), vec![1, 0x10]);
        assert!(parse_hex("abc").is_err());
        assert!(parse_hex("zz").is_err());
        assert!(parse_hex("").is_err());
    }
}
