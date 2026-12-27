//! What is known about the stock application: image, function index, names.

use crate::text::{self, Insn};
use crate::{APP_BASE, Refused, Result, json, refuse, tools::Tools};
use std::collections::{BTreeMap, HashMap};
use std::path::Path;

/// One row of a tab-separated table, by column name.
pub type Row = BTreeMap<String, String>;

/// Index address to run-time address.
const SHIFT: i64 = 0x3800;

/// Python's `csv.DictReader` with `delimiter="\t", quoting=QUOTE_NONE`.
///
/// # Errors
/// When the file cannot be read.
pub fn tsv(path: &Path) -> Result<Vec<Row>> {
    let txt = std::fs::read_to_string(path).map_err(|e| Refused(format!("{}: {e}", path.display())))?;
    let mut lines = txt.lines().filter(|l| !l.is_empty());
    let head: Vec<&str> = lines.next().unwrap_or_default().split('\t').collect();
    Ok(lines.map(|l| head.iter().zip(l.split('\t')).map(|(h, v)| ((*h).into(), v.into())).collect()).collect())
}

fn hex_field(s: &str) -> Result<i64> {
    let s = s.trim();
    i64::from_str_radix(s.strip_prefix("0x").unwrap_or(s), 16).map_err(|e| Refused(format!("bad address {s:?}: {e}")))
}

/// A field of a row, empty when the row has none.
#[must_use]
pub fn field<'a>(row: &'a Row, key: &str) -> &'a str {
    row.get(key).map_or("", String::as_str)
}

fn size_of(row: &Row) -> i64 {
    field(row, "size").parse().unwrap_or(0)
}

/// Security and power-management functions are out of scope for patches (`gen_stock.BARRED`).
#[must_use]
pub fn barred(text: &str) -> bool {
    const ANY: [&str; 17] = [
        "hdcp",
        "key",
        "mbox",
        "mailbox",
        "mbx",
        "secure",
        "secu_",
        "sboot",
        "mboot",
        "signature",
        "verify_image",
        "cipher",
        "crypt",
        "efuse",
        "otp",
        "power_save",
        "standby",
    ];
    let t = text.to_lowercase();
    let word = |c: Option<char>| c.is_some_and(|c| c.is_alphanumeric() || c == '_');
    let bounded = |w: &str, end: bool| {
        t.match_indices(w).any(|(i, _)| {
            let before = t.get(..i).and_then(|s| s.chars().next_back());
            let after = t.get(i + w.len()..).and_then(|s| s.chars().next());
            !(word(before) || end && word(after))
        })
    };
    let pm_part = t.match_indices("pm").any(|(i, _)| {
        let rest = t.get(i + 2..).unwrap_or_default();
        (i == 0 || t.get(..i).is_some_and(|s| s.ends_with('_')))
            && (rest.is_empty() || rest == "\n" || rest.starts_with('_'))
    });
    let power = t.match_indices("power").any(|(i, _)| {
        let rest = t.get(i + 5..).unwrap_or_default();
        let mut skip = rest.chars();
        let one = skip.next().is_some_and(|c| c != '\n') && skip.as_str().starts_with("management");
        one || rest.starts_with("management")
    });
    ANY.iter().any(|w| t.contains(w))
        || bounded("sign", true)
        || bounded("drm", true)
        || bounded("pm", true)
        || ["rsa", "aes", "sha1", "sha256"].iter().any(|w| bounded(w, false))
        || pm_part
        || power
}

/// The stock application and its tables.
#[derive(Debug)]
pub struct Stock {
    /// Where the decompressed application is.
    pub app_path: std::path::PathBuf,
    /// Its bytes.
    pub app: Vec<u8>,
    /// Function index by run-time address.
    pub index: BTreeMap<i64, Row>,
    /// Stock names (without `stock_`).
    pub syms: HashMap<String, Row>,
    cache: std::cell::RefCell<HashMap<(i64, i64), Vec<Insn>>>,
}

/// `[image]` of `api.toml`: size and sha256.
fn image_record(toml: &str) -> (usize, String) {
    let mut inside = false;
    let (mut size, mut sha) = (0, String::new());
    for line in toml.lines() {
        if line.starts_with('[') {
            inside = line.trim() == "[image]";
        } else if let Some((k, v)) = line.split_once('=').filter(|_| inside) {
            match k.trim() {
                "size" => size = v.trim().parse().unwrap_or(0),
                "sha256" => v.trim().trim_matches('"').clone_into(&mut sha),
                _ => {}
            }
        }
    }
    (size, sha)
}

impl Stock {
    /// Load the image and tables below the repository root.
    ///
    /// # Errors
    /// For another image than `stock/api.toml` names, or a missing file.
    pub fn load(root: &Path, app_path: &Path) -> Result<Self> {
        let app = emu_core::dump::read(app_path)?;
        let kit = root.join("compiler/patchkit/stock");
        let (size, sha) = image_record(&std::fs::read_to_string(kit.join("api.toml"))?);
        if app.len() != size || json::sha(&app) != sha {
            refuse!("the application image is not the one stock/api.toml names; refusing to link");
        }
        let mut index = BTreeMap::new();
        for r in tsv(&root.join("compiler/patchkit/functions.tsv"))? {
            index.insert(hex_field(field(&r, "address"))? + SHIFT, r);
        }
        let mut syms = HashMap::new();
        for r in tsv(&kit.join("stock_up2718q.tsv"))? {
            if field(&r, "image_sha256") != sha {
                refuse!(
                    "stock_up2718q.tsv was generated for another image than stock/api.toml names: run gen_stock.py"
                );
            }
            let name = field(&r, "name");
            syms.insert(name.strip_prefix("stock_").unwrap_or(name).to_owned(), r);
        }
        let cache = std::cell::RefCell::default();
        Ok(Self { app_path: app_path.to_owned(), app, index, syms, cache })
    }

    /// Address of a run-time address or a stock name.
    ///
    /// # Errors
    /// For an unknown name.
    pub fn address(&self, reference: &serde_json::Value) -> Result<i64> {
        if let Some(v) = reference.as_i64() {
            return Ok(v);
        }
        let name = reference.as_str().unwrap_or_default();
        let Some(row) = self.syms.get(name.strip_prefix("stock_").unwrap_or(name)) else {
            refuse!("unknown stock name '{name}' (see patchkit/stock/stock_up2718q.tsv, or give the run-time address)");
        };
        hex_field(field(row, "address"))
    }

    /// `(entry, size)` of the indexed function around `addr`.
    ///
    /// # Errors
    /// Outside every function, or in one that is out of scope for patches.
    pub fn containing(&self, addr: i64) -> Result<(i64, i64)> {
        let found = self.index.range(..=addr).rev().find(|&(&a, r)| addr < a + size_of(r));
        let Some((&a, r)) = found else {
            refuse!("{addr:#x} is not inside an indexed function");
        };
        if ["name", "subsystem", "detail"].iter().any(|k| barred(field(r, k))) {
            refuse!("the function at {a:#x} is out of scope for patches (security or power-management code)");
        }
        Ok((a, size_of(r)))
    }

    /// Size in the index of the function at exactly `addr`, else 0.
    #[must_use]
    pub fn size(&self, addr: i64) -> i64 {
        self.index.get(&addr).map_or(0, size_of)
    }

    /// The instructions of `[entry, entry + size)`.
    ///
    /// # Errors
    /// When the decoder fails.
    pub fn decode(&self, tools: &Tools, entry: i64, size: i64) -> Result<Vec<Insn>> {
        if let Some(v) = self.cache.borrow().get(&(entry, size)) {
            return Ok(v.clone());
        }
        let mut v = tools.decode(&self.app_path, entry - APP_BASE, entry, size)?;
        v.retain(|i| i.addr < entry + size);
        self.cache.borrow_mut().insert((entry, size), v.clone());
        Ok(v)
    }

    /// Stack a stock routine can use, with the routines it branches to.
    ///
    /// # Errors
    /// When the decoder fails.
    pub fn stack_depth(&self, tools: &Tools, addr: i64, seen: &mut Vec<i64>) -> Result<i64> {
        let size = self.size(addr);
        if size == 0 || seen.contains(&addr) {
            return Ok(0);
        }
        let (mut frame, mut below) = (0, 0);
        for c in self.decode(tools, addr, size)? {
            let addi = c.op.rsplit_once('.').is_some_and(|(_, t)| t == "addi");
            if let Some(n) = stack_adjust(&c.args).filter(|_| addi) {
                frame = frame.max(n);
            }
            let target = text::branch_target(&c.op, &c.args);
            if let Some(t) = target.filter(|t| !(addr..addr + size).contains(t)) {
                seen.push(addr);
                below = below.max(self.stack_depth(tools, t, seen)?);
                seen.pop();
            }
        }
        Ok(frame + below)
    }
}

/// `N` of the operands `r1,-N` or `r1,r1,-N`.
#[must_use]
pub fn stack_adjust(args: &str) -> Option<i64> {
    let rest = args.strip_prefix("r1,")?;
    number(rest.strip_prefix("r1,").unwrap_or(rest).strip_prefix('-')?)
}

/// `0x..` or decimal digits.
#[must_use]
pub fn number(s: &str) -> Option<i64> {
    match s.strip_prefix("0x") {
        Some(h) if h.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) => i64::from_str_radix(h, 16).ok(),
        None if s.bytes().all(|b| b.is_ascii_digit()) => s.parse().ok(),
        _ => None,
    }
}

/// The whole instructions from `at` covering at least `need` bytes.
///
/// # Errors
/// When `at` is no instruction boundary or the function ends first.
pub fn displaced(code: &[Insn], entry: i64, at: i64, need: i64) -> Result<Vec<Insn>> {
    let Some(start) = code.iter().position(|c| c.addr == at) else {
        refuse!("{at:#x} is not an instruction boundary of the function at {entry:#x}");
    };
    let mut out = Vec::new();
    let mut n = 0;
    for c in code.iter().skip(start) {
        if n >= need {
            break;
        }
        n += c.len;
        out.push(c.clone());
    }
    if n < need {
        refuse!("fewer than {need} bytes of instructions at {at:#x}");
    }
    Ok(out)
}

/// Refuse when a branch of the function lands in the displaced bytes.
///
/// # Errors
/// As described.
pub fn check_landing(code: &[Insn], entry: i64, at: i64, n: i64) -> Result<()> {
    for c in code {
        let t = text::branch_target(&c.op, &c.args);
        let inside = t.is_some_and(|t| at < t && t < at + n);
        let loops = t == Some(at) && at == entry && c.op.rsplit('.').next() != Some("jal");
        if inside || loops {
            refuse!(
                "the branch at {:#x} lands in the displaced bytes {at:#x}..{:#x}; choose another site",
                c.addr,
                at + n
            );
        }
    }
    Ok(())
}
