//! Write the cave and the hooks into a copy of the application.

use crate::json::{J, hex, sha};
use crate::link::Linked;
use crate::plan::{Build, Hook};
use crate::{APP_BASE, BOARD, CAVE_END, HEAP_BASE, HEAP_RESERVE, HEAP_WORD, Result, refuse};

/// One guarded change.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Poke {
    /// Run-time address.
    pub addr: i64,
    /// Stock bytes, hex.
    pub old: String,
    /// New bytes, hex.
    pub new: String,
}

impl Poke {
    fn fields(&self) -> Vec<(&'static str, J)> {
        vec![("addr", J::Int(self.addr)), ("old", J::s(&self.old)), ("new", J::s(&self.new))]
    }
}

/// The result of a build.
#[derive(Debug, Default)]
pub struct Built {
    /// The cave.
    pub linked: Linked,
    /// Every change.
    pub pokes: Vec<Poke>,
    /// The hooks' changes, with the hook.
    pub hooks: Vec<(Poke, Hook)>,
    /// The patched application.
    pub app: Vec<u8>,
}

/// `bg.j`: 111001, a signed 25-bit byte displacement, then 1.
///
/// # Errors
/// When the target is out of reach.
pub fn encode_bg_j(at: i64, target: i64) -> Result<[u8; 4]> {
    let disp = target - at;
    if !(-(1 << 24)..(1 << 24)).contains(&disp) {
        refuse!("bg.j from {at:#x} cannot reach {target:#x}");
    }
    let word = (0b11_1001_u32 << 26) | (((disp & 0x1FF_FFFF) as u32) << 1) | 1;
    Ok(word.to_be_bytes())
}

/// `body` extended to `size` bytes with nops.
///
/// # Errors
/// When the body is longer.
pub fn pad(body: &[u8], size: usize) -> Result<Vec<u8>> {
    let Some(n) = size.checked_sub(body.len()) else {
        refuse!("body of {} bytes does not fit {size}", body.len());
    };
    let mut out = body.to_vec();
    if n == 1 {
        out.push(0);
        return Ok(out);
    }
    if n % 2 == 1 {
        out.extend([0, 0, 0]);
    }
    out.extend([0x80, 0x01].repeat((size - out.len()) / 2));
    Ok(out)
}

fn index(v: i64) -> usize {
    usize::try_from(v).unwrap_or(usize::MAX)
}

/// Overwrite `new.len()` bytes at `off` and return the old ones.
fn patch(app: &mut [u8], off: i64, new: &[u8]) -> Result<Vec<u8>> {
    let start = index(off);
    let Some(slot) = app.get_mut(start..start.saturating_add(new.len())) else {
        refuse!("offset {off:#x} is outside the application");
    };
    let old = slot.to_vec();
    slot.copy_from_slice(new);
    Ok(old)
}

/// The bytes of code that replaces instructions in place.
fn inline_bytes(b: &Build<'_>, h: &Hook, obj: &std::path::Path) -> Result<Vec<u8>> {
    let raw = b.out.join(format!("{}.bin", h.name));
    let ld = b.out.join("inline.ld");
    let stock = std::fs::read_to_string(b.tools.root.join("compiler/patchkit/stock/stock_up2718q.ld"))?;
    std::fs::write(&ld, format!("{stock}\nSECTIONS {{ .text {:#x} : SUBALIGN(1) {{ *(.stub.*) }} }}\n", h.addr))?;
    b.tools.run(
        "lld",
        &[
            &"-flavor",
            &"gnu",
            &"-m",
            &"aeonelf",
            &"-nostdlib",
            &"-e",
            &"0",
            &"-T",
            &ld,
            &"--oformat=binary",
            &"-o",
            &raw,
            &obj,
        ],
    )?;
    let mut bytes = emu_core::dump::read(&raw)?;
    let n = index(h.n);
    if bytes.len() > n && bytes.iter().skip(n).all(|&x| x == 0) {
        bytes.truncate(n);
    }
    if bytes.len() != n {
        refuse!("{:#x}: in-place code links to {} bytes, {n} wanted", h.addr, bytes.len());
    }
    Ok(bytes)
}

fn reserve(b: &Build<'_>, app: &[u8], new: &mut [u8], pokes: &mut Vec<Poke>) -> Result<()> {
    let top = b.desc.get("reserve_heap").and_then(serde_json::Value::as_i64).unwrap_or(0);
    if top == 0 {
        return Ok(());
    }
    if top != HEAP_RESERVE {
        refuse!("reserve_heap = {top:#x}: the reservation is {HEAP_RESERVE:#x}, the loader's");
    }
    let off = index(HEAP_WORD - APP_BASE);
    let stock_word = (HEAP_BASE as u32).to_le_bytes();
    if app.get(off..off + 4) != Some(&stock_word[..]) {
        refuse!("the heap break word of this application is not the stock value");
    }
    let word = (top as u32).to_le_bytes();
    patch(new, HEAP_WORD - APP_BASE, &word)?;
    pokes.push(Poke { addr: HEAP_WORD, old: hex(&stock_word), new: hex(&word) });
    Ok(())
}

fn hook_bytes(b: &Build<'_>, h: &Hook, linked: &Linked) -> Result<Vec<u8>> {
    if let Some(obj) = &h.inline {
        return inline_bytes(b, h, obj);
    }
    let sym = h.target.as_deref().unwrap_or_default();
    let Some((_, (target, _))) = linked.syms.iter().find(|(s, _)| s == sym) else {
        refuse!("{sym} is not in the linked cave");
    };
    pad(&encode_bg_j(h.addr, *target)?, index(h.n))
}

/// Apply the link result and write `app.bin`, `cave.bin`, `pokes.json` and `blob.json`.
///
/// # Errors
/// For a full or used cave, overlapping patches or a wrong heap reservation.
pub fn apply(b: &Build<'_>, linked: Linked) -> Result<Built> {
    let app = &b.stock.app;
    let code = linked.code.clone();
    let coff = b.cave - APP_BASE;
    let len = i64::try_from(code.len()).unwrap_or(i64::MAX);
    if b.cave.saturating_add(len) > CAVE_END {
        refuse!("cave overflow: {len} bytes, {} available", CAVE_END - b.cave);
    }
    if app.iter().skip(index(coff)).take(code.len()).any(|&x| x != 0) {
        refuse!("the cave bytes are not all zero in the stock application");
    }
    let mut new = app.clone();
    patch(&mut new, coff, &code)?;
    let mut pokes = Vec::new();
    if !code.is_empty() {
        pokes.push(Poke { addr: b.cave, old: "00".repeat(code.len()), new: hex(&code) });
    }
    let mut hooks = Vec::new();
    let mut used: Vec<(i64, i64)> = Vec::new();
    for h in &b.hooks {
        let (at, n) = (h.addr, h.n);
        if used.iter().any(|&(a, z)| at < z && a < at + n) {
            refuse!("two patches overlap at {at:#x}");
        }
        used.push((at, at + n));
        let bytes = hook_bytes(b, h, &linked)?;
        patch(&mut new, at - APP_BASE, &bytes)?;
        let start = index(at - APP_BASE);
        let old = app.get(start..start.saturating_add(index(n))).unwrap_or_default();
        let poke = Poke { addr: at, old: hex(old), new: hex(&bytes) };
        pokes.push(poke.clone());
        hooks.push((poke, h.clone()));
    }
    reserve(b, app, &mut new, &mut pokes)?;
    let built = Built { linked, pokes, hooks, app: new };
    write(b, &built)?;
    Ok(built)
}

fn write(b: &Build<'_>, built: &Built) -> Result<()> {
    let code = &built.linked.code;
    std::fs::write(b.out.join("app.bin"), &built.app)?;
    std::fs::write(b.out.join("cave.bin"), code)?;
    let pokes = J::Arr(built.pokes.iter().map(|p| J::Obj(p.fields())).collect());
    std::fs::write(b.out.join("pokes.json"), pokes.dumps(false))?;
    let hooks = built.hooks.iter().map(|(p, h)| {
        let mut f = p.fields();
        f.extend([
            ("kind", J::s(h.kind)),
            ("name", J::s(&h.name)),
            ("target", h.target.as_ref().map_or(J::Null, J::s)),
        ]);
        J::Obj(f)
    });
    let size = i64::try_from(code.len()).unwrap_or(i64::MAX);
    let blob = J::Obj(vec![
        ("schema", J::s("patchkit.blob/1")),
        ("board", J::s(BOARD)),
        ("app_sha256", J::s(sha(&b.stock.app))),
        ("patched_app_sha256", J::s(sha(&built.app))),
        (
            "blob",
            J::Obj(vec![
                ("addr", J::Int(b.cave)),
                ("file", J::s("cave.bin")),
                ("size", J::Int(size)),
                ("sha256", J::s(sha(code))),
            ]),
        ),
        ("hooks", J::Arr(hooks.collect())),
        ("pokes", J::s("pokes.json")),
    ]);
    std::fs::write(b.out.join("blob.json"), blob.dumps(true))?;
    Ok(())
}
