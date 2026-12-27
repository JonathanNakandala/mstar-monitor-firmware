//! The optional `pm_peer` group of a profile (additive to `emu.board/1`): the external front-end chip the monitor PM
//! 8051 talks to over its second UART, and what the machine needs to run that PM next to the application. Absent or
//! `null` means the board has no such peer (the board keeps its `mailbox-hello` stub, or has no mailbox at all).
//!
//! Every value is a `{value, grade, evidence}` triple (or carries `grade` and `evidence` next to its fields): the
//! grade is `C` (confirmed in code or by a run), `I` (inferred), `R` (third-party notes) or `U` (unknown, an assumption
//! the model needs); the evidence is a non-empty text naming the report, address or run. A value without them, a key
//! the schema does not know, or an unmasked PM image (`pm_image.masked` empty) is an error naming its path. The JSON
//! shape is in `emulator-rs/docs/board_profiles.md`. The group is per board: an `extends` child does not inherit it.

use super::Status;
use super::json::{Obj, Res, array, hex_bytes, obj, only, req, req_num, text};
use super::pm_peer_ack::{masked_of, stop_by_image};
use serde_json::Value;
use std::collections::BTreeMap;

/// A profile value with its grade and evidence.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Graded<T> {
    /// The value.
    pub value: T,
    /// `C`, `I`, `R` or `U`.
    pub grade: char,
    /// Where it comes from.
    pub evidence: String,
}

/// A byte range of the PM image that is never read (the key blob).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Masked {
    /// Offset in the PM bank.
    pub offset: u32,
    /// Length.
    pub length: u32,
    /// Grade and evidence.
    pub why: Graded<()>,
}

/// One class/command the front end answers.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct AnswerDef {
    /// Class.
    pub class: u8,
    /// Command.
    pub command: u8,
    /// Reply payload.
    pub payload: Vec<u8>,
    /// Grade and evidence of the whole row.
    pub why: Graded<()>,
}

/// A posted request the front end acknowledges with an empty mirror frame. The reply is an assumption (what the real
/// chip answers is unknown); the row says so with its grade and evidence.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct AckDef {
    /// Class.
    pub class: u8,
    /// Command.
    pub command: u8,
    /// Grade and evidence.
    pub why: Graded<()>,
}

/// The `pm_peer` group.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PmPeer {
    /// How well established the group is.
    pub status: Status,
    /// Flash offset of PM bank 0.
    pub flash_offset: Graded<u32>,
    /// Bytes of bank 0 loaded (from `flash_offset`).
    pub length: Graded<u32>,
    /// Ranges inside bank 0 that are never read (replaced by `fill`).
    pub masked: Vec<Masked>,
    /// PM images (sha12 of bank 0) the profile describes; only set with an empty `masked` and `no_key_range`
    /// (`reviewed-no-key-range`).
    pub image_sha12: Vec<String>,
    /// Per PM image main-loop top, where it differs from `stop_pc` (`boot.stop_pc_by_image`).
    pub stop_pc_by_image: BTreeMap<String, Graded<u32>>,
    /// Byte the masked ranges and the end of the bank read as.
    pub fill: Graded<u8>,
    /// Code range of bank 0 copied into the stand-in for bank 1 (the Keil bank-switch trampolines); the rest of that
    /// stand-in is `RET`.
    pub bank1_stub: Graded<(u32, u32)>,
    /// PM code address where the boot window ends (the main loop top).
    pub stop_pc: Graded<u32>,
    /// PM instructions allowed for the boot window.
    pub boot_limit: Graded<u32>,
    /// UART oscillator in Hz.
    pub osc_hz: Graded<u32>,
    /// Oscillator clocks per PM instruction.
    pub clocks_per_instruction: Graded<u32>,
    /// Application instructions that pass per PM instruction.
    pub ap_per_pm: Graded<u32>,
    /// The front end's answer table.
    pub answers: Vec<AnswerDef>,
    /// Posted requests acknowledged with an empty reply (`front_end.ack_posted`); empty: evidence-only front end.
    pub acks: Vec<AckDef>,
    /// The machine attaches the link by itself when it is built (`attach_by_default`, default true).
    pub attach_by_default: bool,
    /// Forwarder status the PM reports for a reply it accepts, and for one whose class/command/header differ (recorded
    /// observations; not behaviour of the peer).
    pub status_codes: BTreeMap<String, Graded<u8>>,
}

const GRADES: &str = "CIRU";

pub(super) fn graded_of(o: &Obj, path: &str) -> Res<Graded<()>> {
    let grade = text(o, "grade", path)?;
    let mut chars = grade.chars();
    let g = match (chars.next(), chars.next()) {
        (Some(g), None) if GRADES.contains(g) => g,
        _ => return Err(format!("{path}.grade: one of C, I, R, U (got {grade:?})")),
    };
    let evidence = text(o, "evidence", path)?;
    if evidence.trim().is_empty() {
        return Err(format!("{path}.evidence: cite the report, address or run"));
    }
    Ok(Graded { value: (), grade: g, evidence })
}

pub(super) fn with<T>(g: Graded<()>, value: T) -> Graded<T> {
    Graded { value, grade: g.grade, evidence: g.evidence }
}

pub(super) fn cited_num(parent: &Obj, key: &str, path: &str) -> Res<Graded<u32>> {
    let p = format!("{path}.{key}");
    let o = obj(req(parent, key, path)?, &p)?;
    only(o, &p, &["value", "grade", "evidence"])?;
    Ok(with(graded_of(o, &p)?, req_num(o, "value", &p)?))
}

fn cited_byte(parent: &Obj, key: &str, path: &str) -> Res<Graded<u8>> {
    let n = cited_num(parent, key, path)?;
    let value = u8::try_from(n.value).map_err(|_| format!("{path}.{key}.value: one byte"))?;
    Ok(Graded { value, grade: n.grade, evidence: n.evidence })
}

fn group<'a>(o: &'a Obj, key: &str, path: &str, allowed: &[&str]) -> Res<(&'a Obj, String)> {
    let p = format!("{path}.{key}");
    let g = obj(req(o, key, path)?, &p)?;
    only(g, &p, allowed)?;
    Ok((g, p))
}

fn answers_of(front: &Obj, path: &str) -> Res<Vec<AnswerDef>> {
    let mut out: Vec<AnswerDef> = Vec::new();
    for (i, a) in array(front, "answers", path)?.iter().enumerate() {
        let p = format!("{path}.answers[{i}]");
        let a = obj(a, &p)?;
        only(a, &p, &["class", "command", "payload", "grade", "evidence"])?;
        let byte = |key: &str| u8::try_from(req_num(a, key, &p)?).map_err(|_| format!("{p}.{key}: one byte"));
        let (class, command) = (byte("class")?, byte("command")?);
        if out.iter().any(|x| (x.class, x.command) == (class, command)) {
            return Err(format!("{p}: class {class:#x} command {command:#x} listed twice"));
        }
        let payload = hex_bytes(&text(a, "payload", &p)?, &format!("{p}.payload"))?;
        if payload.len() + 7 > emu_devices::front_end::MAX_FRAME {
            return Err(format!("{p}.payload: longer than a frame can carry"));
        }
        out.push(AnswerDef { class, command, payload, why: graded_of(a, &p)? });
    }
    Ok(out)
}

fn acks_of(front: &Obj, path: &str) -> Res<Vec<AckDef>> {
    let Some(list) = front.get("ack_posted").filter(|v| !v.is_null()) else { return Ok(Vec::new()) };
    let list = list.as_array().ok_or_else(|| format!("{path}.ack_posted: expected an array"))?;
    let mut out: Vec<AckDef> = Vec::new();
    for (i, a) in list.iter().enumerate() {
        let p = format!("{path}.ack_posted[{i}]");
        let a = obj(a, &p)?;
        only(a, &p, &["class", "command", "grade", "evidence"])?;
        let byte = |key: &str| u8::try_from(req_num(a, key, &p)?).map_err(|_| format!("{p}.{key}: one byte"));
        let (class, command) = (byte("class")?, byte("command")?);
        if out.iter().any(|x| (x.class, x.command) == (class, command)) {
            return Err(format!("{p}: class {class:#x} command {command:#x} listed twice"));
        }
        out.push(AckDef { class, command, why: graded_of(a, &p)? });
    }
    Ok(out)
}

fn attach_of(o: &Obj, path: &str) -> Res<bool> {
    match o.get("attach_by_default") {
        None | Some(Value::Null) => Ok(true),
        Some(Value::Bool(b)) => Ok(*b),
        Some(_) => Err(format!("{path}.attach_by_default: true or false")),
    }
}

pub(super) fn pm_peer_of(top: &Obj, statuses: &mut BTreeMap<String, Status>) -> Res<Option<PmPeer>> {
    let Some(v) = top.get("pm_peer").filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let (path, o) = ("$.pm_peer", obj(v, "$.pm_peer")?);
    only(o, path, &["status", "attach_by_default", "pm_image", "boot", "timing", "front_end"])?;
    let status = super::json::status(o, path)?;
    if status == super::Status::Guess {
        return Err(format!("{path}.status: \"guess\" is only for the board groups"));
    }
    statuses.insert("pm_peer".to_owned(), status);
    let (image, ip) = group(
        o,
        "pm_image",
        path,
        &["flash_offset", "length", "masked", "fill", "bank1_stub", "no_key_range", "image_sha12"],
    )?;
    let (boot, bp) = group(o, "boot", path, &["stop_pc", "limit", "stop_pc_by_image"])?;
    let (timing, tp) =
        group(o, "timing", path, &["osc_hz", "clocks_per_instruction", "ap_instructions_per_pm_instruction"])?;
    let (front, fp) = group(o, "front_end", path, &["answers", "ack_posted", "status_codes"])?;
    let (flash_offset, length) = (cited_num(image, "flash_offset", &ip)?, cited_num(image, "length", &ip)?);
    if length.value == 0 || length.value > 0x1_0000 {
        return Err(format!("{ip}.length.value: between 1 and 0x10000 (one PM bank)"));
    }
    let (sp, stub) = (format!("{ip}.bank1_stub"), obj(req(image, "bank1_stub", &ip)?, &format!("{ip}.bank1_stub"))?);
    only(stub, &sp, &["from", "to", "grade", "evidence"])?;
    let (from, to) = (req_num(stub, "from", &sp)?, req_num(stub, "to", &sp)?);
    if from >= to || to > 0x1_0000 {
        return Err(format!("{sp}: from < to <= 0x10000"));
    }
    let mut codes = BTreeMap::new();
    if let Some(Value::Object(c)) = front.get("status_codes").filter(|v| !v.is_null()) {
        for key in c.keys() {
            codes.insert(key.clone(), cited_byte(c, key, &format!("{fp}.status_codes"))?);
        }
    }
    let ap_per_pm = cited_num(timing, "ap_instructions_per_pm_instruction", &tp)?;
    if ap_per_pm.value == 0 {
        return Err(format!("{tp}.ap_instructions_per_pm_instruction.value: above 0"));
    }
    let (masked, image_sha12) = masked_of(image, &ip)?;
    Ok(Some(PmPeer {
        status,
        flash_offset,
        length,
        masked,
        stop_pc_by_image: stop_by_image(boot, &bp, &image_sha12)?,
        image_sha12,
        fill: cited_byte(image, "fill", &ip)?,
        bank1_stub: with(graded_of(stub, &sp)?, (from, to)),
        stop_pc: cited_num(boot, "stop_pc", &bp)?,
        boot_limit: cited_num(boot, "limit", &bp)?,
        osc_hz: cited_num(timing, "osc_hz", &tp)?,
        clocks_per_instruction: cited_num(timing, "clocks_per_instruction", &tp)?,
        ap_per_pm,
        answers: answers_of(front, &fp)?,
        acks: acks_of(front, &fp)?,
        attach_by_default: attach_of(o, path)?,
        status_codes: codes,
    }))
}

impl super::Board {
    /// The profile's `pm_peer` group (`None`: the board has no front-end peer). The profile was validated when it was
    /// parsed, so this cannot fail on a board that came from [`super::Board::parse`].
    #[must_use]
    pub fn pm_peer(&self) -> Option<PmPeer> {
        let top = self.raw.as_object()?;
        pm_peer_of(top, &mut BTreeMap::new()).ok().flatten()
    }
}

impl super::Board {
    /// This board with the PM link switched off (`emu --no-pm-peer`): the group is dropped, the `mailbox-hello` stub of
    /// the profile serves the mailbox as it did before. The profile digest (and so the boot cache key) changes.
    #[must_use]
    pub fn without_pm_peer(mut self) -> Self {
        if let Some(top) = self.raw.as_object_mut() {
            top.remove("pm_peer");
            top.insert("pm_peer_off".to_owned(), Value::Bool(true));
        }
        self
    }

    /// This board with an evidence-only front end: the posted-request acknowledgements (assumptions) are dropped, so only
    /// the hello is answered (`emu --pm-peer-evidence-only`). A board without the group is returned unchanged.
    #[must_use]
    pub fn pm_peer_evidence_only(mut self) -> Self {
        let acks = self.raw.pointer_mut("/pm_peer/front_end").and_then(Value::as_object_mut);
        if let Some(front) = acks {
            front.remove("ack_posted");
        }
        self
    }

    /// True if [`Board::without_pm_peer`] was applied.
    #[must_use]
    pub fn pm_peer_disabled(&self) -> bool {
        self.raw.get("pm_peer_off").and_then(Value::as_bool) == Some(true)
    }
}
