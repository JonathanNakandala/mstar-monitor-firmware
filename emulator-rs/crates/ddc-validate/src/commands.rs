//! The commands of `ddc-validate`: read the input, check it, fill one [`Report`].

use ddc_validate::board::Rules;
use ddc_validate::caps::{Caps, VcpEntry};
use ddc_validate::cli::Args;
use ddc_validate::report::{hex, parse_hex};
use ddc_validate::summary::Report;
use ddc_validate::vendor::Family;
use ddc_validate::{caps as rules_caps, ddcutil as saved_text, emu as runner, firmware, fuzz, msg, trace as recording};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::path::PathBuf;

const NOT_SAFE: &str =
    "Well formed does not mean safe to send: this check does not know what a message does to a monitor.";

fn rules(a: &Args) -> Result<Rules, String> {
    match (a.one("--board"), a.one("--family")) {
        (Some(_), Some(_)) => Err("give --board or --family, not both".into()),
        (Some(id), None) => Rules::for_id(id),
        (None, Some(f)) => {
            let family = Family::parse(f).ok_or_else(|| format!("unknown family {f}: standard, dell or mstar"))?;
            Ok(Rules { family, ..Rules::default() })
        }
        (None, None) => Ok(Rules::default()),
    }
}

fn report(checked: String, rules: &Rules) -> Report {
    Report { checked, rules: rules.describe(), ..Report::default() }
}

fn read(path: &str) -> Result<String, String> {
    let bytes = if path == "-" {
        let mut buffer = Vec::new();
        std::io::Read::read_to_end(&mut std::io::stdin(), &mut buffer).map(|_| buffer)
    } else {
        emu_core::dump::read(path)
    };
    bytes.map(|b| String::from_utf8_lossy(&b).into_owned()).map_err(|e| format!("{path}: {e}"))
}

fn plural(n: usize, one: &str, many: &str) -> String {
    format!("{n} {}", if n == 1 { one } else { many })
}

fn codes(list: &[VcpEntry]) -> Value {
    list.iter().map(|e| json!({"code": format!("{:02X}", e.code), "values": e.values.as_deref().map(codes)})).collect()
}

fn add_list(r: &mut Report, c: &Caps) {
    let names: Vec<&str> = c.tags.iter().map(|t| t.0.as_str()).collect();
    r.data.insert("list".into(), json!({"parts": names, "cmds": hex(&c.cmds), "codes": codes(&c.vcp)}));
}

pub(crate) fn frame(a: &Args) -> Result<u8, String> {
    let rules = rules(a)?;
    let reply = a.has("--reply");
    if a.bare.is_empty() {
        return Err("give at least one message in hex".into());
    }
    let from = if reply { "from the monitor" } else { "to the monitor" };
    let mut r = report(format!("{} {from}", plural(a.bare.len(), "message", "messages")), &rules);
    let mut messages = Vec::new();
    for text in &a.bare {
        let bytes = parse_hex(text)?;
        let findings = if reply {
            msg::check_reply(&bytes, None).1
        } else {
            let (parsed, mut f) = msg::check_request(&bytes, rules.family);
            f.extend(rules.buffer.and_then(|n| msg::check_buffer(&parsed, n)));
            f
        };
        if findings.is_empty() {
            r.details.push(format!("{}: ok", hex(&bytes)));
        }
        for f in &findings {
            r.add(&hex(&bytes), f);
        }
        messages.push(hex(&bytes));
    }
    if !reply {
        r.remarks.push(NOT_SAFE.into());
    }
    r.data.insert("messages".into(), json!(messages));
    Ok(r.print(a.has("--json")))
}

pub(crate) fn caps(a: &Args) -> Result<u8, String> {
    let rules = rules(a)?;
    let text = match (a.one("--file"), a.bare.first()) {
        (Some(_), Some(_)) => return Err("give the text or --file, not both".into()),
        (Some(path), None) => read(path)?.trim_end_matches(['\n', '\r']).to_owned(),
        (None, Some(text)) => text.clone(),
        (None, None) => return Err("give the list in quotes, or --file FILE".into()),
    };
    if !text.starts_with('(') && saved_text::parse(&text).is_ok() {
        return Err("this looks like output of ddcutil: use `ddc-validate ddcutil FILE`".into());
    }
    let (c, findings) = rules_caps::parse(&text);
    let mut r = report(format!("a list of supported codes with {}", plural(c.vcp.len(), "code", "codes")), &rules);
    for f in &findings {
        r.add("list", f);
    }
    r.details.insert(0, format!("cmds {} / vcp {} entries / {} parts", hex(&c.cmds), c.vcp.len(), c.tags.len()));
    add_list(&mut r, &c);
    r.data.insert("text".into(), text.into());
    Ok(r.print(a.has("--json")))
}

pub(crate) fn ddcutil(a: &Args) -> Result<u8, String> {
    let rules = rules(a)?;
    let path = a.bare.first().ok_or("give the file with the saved output, or - for standard input")?;
    let saved = saved_text::parse(&read(path)?)?;
    let (c, findings) = saved_text::check(&saved);
    let checked = format!(
        "saved ddcutil output: a list with {}, and {} to `getvcp`",
        plural(c.vcp.len(), "code", "codes"),
        plural(saved.values.len(), "answer", "answers")
    );
    let mut r = report(checked, &rules);
    if saved.skipped > 0 {
        r.remarks.push(format!(
            "{} not used. Such lines can hold a serial number, so they are not shown.",
            plural(saved.skipped, "other line was", "other lines were")
        ));
    }
    for (line, f) in &findings {
        r.add(&format!("line {line}"), f);
    }
    add_list(&mut r, &c);
    let values: Vec<Value> = saved
        .values
        .iter()
        .map(|(line, code, s)| json!({"line": line, "code": format!("{code:02X}"), "state": state(*s)}))
        .collect();
    r.data.insert("values".into(), values.into());
    r.data.insert("text".into(), json!(saved.text.as_ref().map(|t| &t.1)));
    r.data.insert("lines_not_used".into(), saved.skipped.into());
    Ok(r.print(a.has("--json")))
}

fn state(s: saved_text::State) -> Value {
    use saved_text::State;
    match s {
        State::Range { current, max } => json!({"current": current, "max": max}),
        State::Choice(v) => json!({"value": v.map(|v| format!("{v:02X}"))}),
        State::Unsupported => "unsupported".into(),
        State::Failed => "failed".into(),
    }
}

pub(crate) fn trace(a: &Args) -> Result<u8, String> {
    let rules = rules(a)?;
    let events = recording::parse(&read(a.bare.first().ok_or("give a recording")?)?)?;
    let findings = recording::check(&events, &rules);
    let mut r = report(format!("a recording with {}", plural(events.len(), "message", "messages")), &rules);
    if events.is_empty() {
        r.not_judged = Some("The recording is empty.".into());
    }
    for (line, f) in &findings {
        r.add(&format!("line {line}"), f);
    }
    r.details.push(format!(
        "{}, {}",
        plural(events.len(), "frame", "frames"),
        plural(findings.len(), "finding", "findings")
    ));
    r.data.insert("messages".into(), events.len().into());
    Ok(r.print(a.has("--json")))
}

pub(crate) fn emu(a: &Args) -> Result<u8, String> {
    let program = PathBuf::from(a.one("--emu").ok_or("--emu PROGRAM (the emu binary) is required")?);
    let image = a.one("--image").ok_or("--image FIRMWARE is required")?;
    let mut payloads = a.all("--msg").iter().map(|m| parse_hex(m)).collect::<Result<Vec<_>, _>>()?;
    if let Some(n) = a.number("--fuzz")? {
        payloads.extend(fuzz::payload_corpus(a.number("--seed")?.unwrap_or(1), n as usize));
    }
    if payloads.is_empty() {
        return Err("give --msg HEX or --fuzz N".into());
    }
    let mut rules = rules(a)?;
    if a.one("--board").is_none() {
        // The emulator picks the board from the image; use the same one, but keep a --family given by hand.
        if let Ok((_, board)) = firmware::read(image, None) {
            let family = a.one("--family").map(|_| rules.family);
            rules = Rules::for_board(&board)?;
            rules.family = family.unwrap_or(rules.family);
        }
    }
    let mut extra: Vec<String> = Vec::new();
    let limit = a.number("--limit")?.or(rules.limit).map(|n| n.to_string());
    for (flag, value) in [("--ddc-map", a.one("--ddc-map").map(str::to_owned)), ("--limit", limit)] {
        extra.extend(value.into_iter().flat_map(|v| [flag.to_owned(), v]));
    }
    let chunk = a.number("--chunk")?.unwrap_or(200) as usize;
    let runs = runner::run(&program, &PathBuf::from(image), &payloads, chunk, &extra)?;
    let mut r = report(format!("what the firmware does with {}", plural(runs.len(), "message", "messages")), &rules);
    let (mut clean, mut ended, mut first) = (0usize, BTreeMap::<&str, usize>::new(), BTreeMap::new());
    for run in &runs {
        *ended.entry(&run.ended).or_default() += 1;
        let findings = runner::judge(run, rules.family);
        clean += usize::from(findings.is_empty());
        let place = format!("{} -> {}", hex(&run.sent), hex(&run.reply));
        for f in &findings {
            r.add(&place, f);
            let e = first.entry(f.rule).or_insert_with(|| (0usize, format!("{place}: {f}")));
            e.0 += 1;
        }
    }
    if !a.has("-v") {
        r.details = first.iter().map(|(rule, (n, example))| format!("{rule}: {n} (first: {example})")).collect();
    }
    let ended_text: Vec<String> = ended.iter().map(|(how, n)| format!("{how} {n}")).collect();
    r.details.push(format!(
        "{}, {clean} clean; ended: {}",
        plural(runs.len(), "message", "messages"),
        ended_text.join(", ")
    ));
    r.remarks.push("From the emulator, not from a real monitor.".into());
    r.data.insert("messages".into(), runs.len().into());
    r.data.insert("clean".into(), clean.into());
    r.data.insert("ended".into(), json!(ended));
    Ok(r.print(a.has("--json")))
}

pub(crate) fn corpus(a: &Args) -> Result<u8, String> {
    let seed = a.number("--seed")?.unwrap_or(1);
    let n = a.number("--count")?.unwrap_or(100) as usize;
    let list = match a.bare.first().map(String::as_str) {
        Some("frames") => fuzz::frame_corpus(seed, n),
        Some("payloads") => fuzz::payload_corpus(seed, n),
        _ => return Err("corpus frames or corpus payloads".into()),
    };
    // In the output itself, so that a saved file carries it too. `emu ddc --file` skips `#` lines.
    println!(
        "# NEVER SEND THESE TO A MONITOR. Broken and random messages for the emulator: some save settings, erase the flash or"
    );
    println!("# stop the monitor for good.");
    for p in list {
        println!("{}", hex(&p));
    }
    Ok(0)
}
