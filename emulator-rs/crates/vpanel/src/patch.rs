//! The `[[edit]]` rows of a mstarfw patch `.toml` that target the decompressed application (`target = "app"`).
//! A small reader for exactly that shape; `description` and other keys are ignored.

use emu_machine::Machine;

/// Offset in the decompressed application -> RAM address.
const APP_TO_RAM: u32 = 0x0020_3800;

/// One byte edit of the application.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Edit {
    /// Offset in the decompressed application.
    pub offset: u32,
    /// Bytes expected there.
    pub old: Vec<u8>,
    /// Bytes written.
    pub new: Vec<u8>,
}

fn hex(text: &str) -> Option<Vec<u8>> {
    let t: Vec<u8> = text.bytes().filter(|b| !b.is_ascii_whitespace()).collect();
    if t.is_empty() || !t.len().is_multiple_of(2) {
        return None;
    }
    t.chunks(2).map(|c| u8::from_str_radix(std::str::from_utf8(c).ok()?, 16).ok()).collect()
}

fn value(line: &str) -> Option<(&str, &str)> {
    let (k, v) = line.split_once('=')?;
    let v = v.trim();
    let v = match v.strip_prefix('"') {
        Some(rest) => rest.split('"').next()?,
        None => v.split('#').next()?.trim(),
    };
    Some((k.trim(), v))
}

fn number(v: &str) -> Option<u32> {
    let v = v.replace('_', "");
    v.strip_prefix("0x").map_or_else(|| v.parse().ok(), |h| u32::from_str_radix(h, 16).ok())
}

#[derive(Default)]
struct Row {
    target: Option<String>,
    offset: Option<u32>,
    old: Option<Vec<u8>>,
    new: Option<Vec<u8>>,
}

impl Row {
    fn finish(self) -> Result<Edit, String> {
        if self.target.as_deref() != Some("app") {
            return Err("only edits with target = \"app\" can be applied to the running RAM copy".into());
        }
        match (self.offset, self.old, self.new) {
            (Some(offset), Some(old), Some(new)) if old.len() == new.len() => Ok(Edit { offset, old, new }),
            _ => Err("an edit needs offset, old and new (hex, equal length)".into()),
        }
    }
}

/// The edits of a patch file.
///
/// # Errors
/// An edit that is not a plain application byte edit, or a file with none.
pub fn parse(text: &str) -> Result<Vec<Edit>, String> {
    let (mut out, mut row) = (Vec::new(), None::<Row>);
    for line in text.lines().map(str::trim) {
        if line.starts_with('[') {
            if let Some(r) = row.take() {
                out.push(r.finish()?);
            }
            row = (line == "[[edit]]").then(Row::default);
        } else if let (Some(r), Some((k, v))) = (row.as_mut(), value(line)) {
            match k {
                "target" => r.target = Some(v.to_string()),
                "offset" => r.offset = number(v),
                "old" => r.old = hex(v),
                "new" => r.new = hex(v),
                _ => {}
            }
        }
    }
    if let Some(r) = row {
        out.push(r.finish()?);
    }
    if out.is_empty() {
        return Err("no [[edit]] rows in the patch".into());
    }
    Ok(out)
}

/// Writes `edit` into the application in RAM, if the old bytes are there.
///
/// # Errors
/// Other bytes at that place, or an address outside memory.
pub fn apply(machine: &mut Machine, edit: &Edit) -> Result<(), String> {
    let at = edit.offset.checked_add(APP_TO_RAM).ok_or("patch offset out of range")?;
    if machine.read_memory(at, edit.old.len()).map_err(|e| format!("patch: {e}"))? != edit.old {
        return Err(format!("patch: bytes at application offset {:#x} are not the expected old value", edit.offset));
    }
    machine.write_memory(at, &edit.new).map_err(|e| format!("patch: {e}"))
}
