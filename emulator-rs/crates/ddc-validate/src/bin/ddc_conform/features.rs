//! Capability string, timing report, Get/Set VCP semantics and the input source (VCP 60).

use super::session::{Session, frame, shown};
use ddc_validate::Severity;
use ddc_validate::caps::{self, Caps, VcpEntry};
use ddc_validate::report::hex;

/// Codes MCCS defines as write-only: they are advertised but need not answer Get.
const WRITE_ONLY: [u8; 5] = [0x04, 0x05, 0x06, 0x08, 0xB0];
const CONTINUOUS: [u8; 9] = [0x10, 0x12, 0x16, 0x18, 0x1A, 0x62, 0x6C, 0x6E, 0x87];

fn codes(list: &[u8]) -> String {
    if list.is_empty() { "none".into() } else { hex(list) }
}

/// The capability string, read in fragments until an empty one.
fn read_caps(s: &mut Session) -> Result<Option<String>, String> {
    let (mut frags, mut offset) = (Vec::new(), 0u16);
    s.reset()?;
    loop {
        let [hi, lo] = offset.to_be_bytes();
        let d = s.send(&[0xF3, hi, lo])?;
        let Some([0xE3, h, l, data @ ..]) = d.as_deref() else {
            s.judge("caps-readout", false, &format!("offset {offset}: not a capabilities reply"));
            return Ok(None);
        };
        if u16::from_be_bytes([*h, *l]) != offset {
            s.judge("caps-readout", false, &format!("offset {offset}: reply names another offset"));
            return Ok(None);
        }
        if data.is_empty() {
            break;
        }
        frags.push((offset, data.to_vec()));
        offset += data.len() as u16;
        if frags.len() > 80 {
            s.judge("caps-readout", false, "no empty fragment after 80");
            return Ok(None);
        }
    }
    let (text, findings) = caps::reassemble(&frags);
    s.judge("caps-readout", findings.is_empty(), &format!("{} bytes, ends with an empty fragment", text.len()));
    Ok(Some(text))
}

fn check_caps(s: &mut Session) -> Result<Caps, String> {
    let Some(text) = read_caps(s)? else { return Ok(Caps::default()) };
    s.remark("caps-string", &text);
    let (parsed, findings) = caps::parse(&text);
    let errors: Vec<String> = findings.iter().map(ToString::to_string).collect();
    let detail = errors.join("; ");
    if findings.iter().any(|f| f.severity == Severity::Error) {
        s.verdict("caps-grammar", "FAIL", &detail);
    } else {
        s.soft("caps-grammar", findings.is_empty(), &detail);
    }
    let names: Vec<&str> = parsed.tags.iter().map(|t| t.0.as_str()).collect();
    let missing: Vec<&str> =
        ["prot", "type", "model", "cmds", "vcp", "mccs_ver"].into_iter().filter(|t| !names.contains(t)).collect();
    s.judge("caps-tags", missing.is_empty(), &format!("missing: {}", missing.join(" ")));
    Ok(parsed)
}

fn timing_report(s: &mut Session) -> Result<(), String> {
    s.reset()?;
    let d = s.send(&[0x07])?;
    let ok = matches!(d.as_deref(), Some([0x4E, _, _, _, _, _]));
    s.judge("timing-report", ok, &d.map_or_else(|| "no reply".into(), |d| hex(&d)));
    Ok(())
}

/// Get on all 256 codes against the advertised list.
fn sweep(s: &mut Session, advertised: &[u8]) -> Result<(), String> {
    let (mut answers, mut shapes, mut over) = (Vec::new(), Vec::new(), Vec::new());
    let mut broken = 0;
    for code in 0..=255u8 {
        s.reset()?;
        match s.get(code)? {
            Some(v) if v.result == 0 => {
                answers.push(code);
                if CONTINUOUS.contains(&code) && v.current > v.max {
                    over.push(code);
                }
            }
            Some(v) if v.max != 0 || v.current != 0 => shapes.push(code),
            Some(_) => {}
            None => broken += 1,
        }
    }
    let silent: Vec<u8> =
        advertised.iter().copied().filter(|c| !answers.contains(c) && !WRITE_ONLY.contains(c)).collect();
    s.judge("get-advertised", silent.is_empty(), &format!("advertised but unsupported: {}", codes(&silent)));
    let hidden: Vec<u8> = answers.iter().copied().filter(|c| !advertised.contains(c)).collect();
    s.soft("get-unadvertised", hidden.is_empty(), &format!("{} answer: {}", hidden.len(), codes(&hidden)));
    let readable: Vec<u8> = answers.iter().copied().filter(|c| WRITE_ONLY.contains(c)).collect();
    s.soft("get-write-only", readable.is_empty(), &format!("write-only codes that answer: {}", codes(&readable)));
    s.soft("get-unsupported-shape", shapes.is_empty(), &format!("{} unsupported replies carry values", shapes.len()));
    s.judge("get-no-reply", broken == 0, &format!("{broken} codes get something else than a Get VCP reply"));
    s.judge("get-current-within-max", over.is_empty(), &codes(&over));
    Ok(())
}

fn continuous(s: &mut Session, advertised: &[u8]) -> Result<(), String> {
    for code in CONTINUOUS.into_iter().filter(|c| advertised.contains(c)) {
        s.reset()?;
        let Some(v) = s.get(code)?.filter(|v| v.result == 0) else { continue };
        let mut wrong = Vec::new();
        for want in [v.max / 2, v.max * 3 / 10, v.max] {
            s.set(code, want)?;
            let got = s.current(code)?;
            if got != Some(want) {
                wrong.push(format!("set {want} read {}", shown(got)));
            }
        }
        s.judge(&format!("set-readback-{code:02X}"), wrong.is_empty(), &format!("max {} {}", v.max, wrong.join(", ")));
        s.reset()?;
        let mut over = Vec::new();
        for want in [v.max.saturating_add(1), 0x0100, 0xFFFF] {
            s.set(code, want)?;
            let got = s.current(code)?;
            if got.is_some_and(|g| g > v.max) || (want == 0x0100 && v.max < 256 && got == Some(0)) {
                over.push(format!("set {want} read {}", shown(got)));
            }
        }
        s.judge(&format!("set-out-of-range-{code:02X}"), over.is_empty(), &over.join(", "));
    }
    Ok(())
}

fn discrete(s: &mut Session, entry: &VcpEntry, list: &[VcpEntry]) -> Result<(), String> {
    let code = entry.code;
    // AA is read-only in MCCS and codes from E0 up are vendor-defined: not read back is not a fault by itself.
    let strict = code < 0xE0 && code != 0xAA;
    let mut wrong = Vec::new();
    for value in list.iter().map(|v| u16::from(v.code)) {
        // D6 values above 1 switch the monitor off; what it answers afterwards is not a readback fault.
        if code == 0xD6 && value > 1 {
            continue;
        }
        s.reset()?;
        s.set(code, value)?;
        // Only the low byte of a non-continuous value is defined.
        let got = s.current(code)?.map(|g| g & 0xFF);
        if got != Some(value) {
            wrong.push(format!("{value:02X}->{}", got.map_or_else(|| "none".into(), |g| format!("{g:02X}"))));
        }
    }
    let detail = format!("{} listed, not read back: {}", list.len(), wrong.join(" "));
    let name = format!("set-listed-{code:02X}");
    if strict {
        s.judge(&name, wrong.is_empty(), &detail);
    } else {
        s.soft(&name, wrong.is_empty(), &detail);
    }
    s.reset()?;
    let before = s.current(code)?;
    let unlisted = (0x20..=0xEEu8).rev().find(|v| list.iter().all(|e| e.code != *v)).unwrap_or(0xEE);
    s.set(code, u16::from(unlisted))?;
    let after = s.current(code)?;
    let detail = format!("set {unlisted:02X}: {} -> {}", shown(before), shown(after));
    s.judge(&format!("set-unlisted-{code:02X}"), before == after, &detail);
    Ok(())
}

/// VCP 60 must name the input on screen, whatever port asks.
fn input_source(s: &mut Session, listed: &[u8], port_var: Option<u32>) -> Result<(), String> {
    let mut seen = Vec::new();
    let ports = if s.map.buffer_size == 0 { 1 } else { 4 };
    if let Some(at) = port_var {
        for port in 0..3u8 {
            s.reset()?;
            s.poke(at, port)?;
            seen.push((port, s.current(0x60)?));
        }
    } else {
        for port in 0..ports {
            s.reset()?;
            let d = s.raw(&frame(&[1, 0x60]), port)?;
            let v = Session::parse_get(0x60, d.as_deref()).filter(|v| v.result == 0);
            seen.push((port as u8, v.map(|v| v.current)));
        }
    }
    let answers: Vec<u16> = seen.iter().filter_map(|x| x.1).collect();
    let same = answers.windows(2).all(|w| w.first() == w.last());
    let ports: Vec<String> = seen.iter().map(|(p, v)| format!("port{p}={}", shown(*v))).collect();
    let how = if port_var.is_some() { "poked source-port byte" } else { "asked on each port buffer" };
    if answers.len() < 2 {
        s.verdict("input-60-same-on-all-ports", "SKIP", &format!("{how}: {}", ports.join(" ")));
    } else {
        s.judge("input-60-same-on-all-ports", same, &format!("{how}: {}", ports.join(" ")));
    }
    let odd: Vec<u16> =
        answers.iter().copied().filter(|v| !listed.iter().any(|l| u16::from(*l) == (*v & 0xFF))).collect();
    s.judge(
        "input-60-value-listed",
        odd.is_empty(),
        &format!(
            "listed {}; unlisted answers: {}; answers {answers:04X?}",
            codes(listed),
            if odd.is_empty() { "none".into() } else { format!("{odd:04X?}") }
        ),
    );
    Ok(())
}

pub(crate) fn checks(s: &mut Session, port_var: Option<u32>) -> Result<(), String> {
    let caps = check_caps(s)?;
    timing_report(s)?;
    let advertised: Vec<u8> = caps.vcp.iter().map(|e| e.code).collect();
    sweep(s, &advertised)?;
    continuous(s, &advertised)?;
    for e in &caps.vcp {
        if let Some(list) = e.values.as_deref() {
            discrete(s, e, list)?;
        }
    }
    let listed: Vec<u8> = caps
        .vcp
        .iter()
        .find(|e| e.code == 0x60)
        .and_then(|e| e.values.as_deref())
        .map(|v| v.iter().map(|x| x.code).collect())
        .unwrap_or_default();
    input_source(s, &listed, port_var)
}

/// Which input values a Set VCP 60 acts on, seen in the watched RAM bytes (the settings that hold the selected input).
pub(crate) fn switch_values(s: &mut Session, watch: &[u32]) -> Result<(), String> {
    if watch.is_empty() {
        return Ok(());
    }
    for value in [0x01u16, 0x03, 0x06, 0x09, 0x0F, 0x10, 0x11, 0x12] {
        s.reset()?;
        let mut before = Vec::new();
        for a in watch {
            before.push(s.peek(*a)?);
        }
        s.set(0x60, value)?;
        let mut after = Vec::new();
        for a in watch {
            after.push(s.peek(*a)?);
        }
        s.verdict(&format!("set-60-{value:02X}"), "NOTE", &format!("watched {before:02X?} -> {after:02X?}"));
    }
    Ok(())
}
