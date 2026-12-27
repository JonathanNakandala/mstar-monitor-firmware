//! Everything the checker reads: two images, stock function names, the instruction confidence table, a policy, the
//! list of registers interrupts do not save, and the patch description (what the author meant to change).

use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

/// What is checked against the stock application.
#[derive(Debug)]
pub enum Target {
    /// A patched application of the same size.
    Patched(Vec<u8>),
    /// A loader module file (`AEMD` header plus body).
    Module(Vec<u8>),
    /// A slot file (`AESL` header plus body) that writes the hooks the description lists.
    Slot(Vec<u8>),
}

/// The inputs of one run.
#[derive(Debug)]
pub struct Input {
    /// The stock decompressed application.
    pub stock: Vec<u8>,
    /// The thing to check.
    pub target: Target,
    /// Run-time address of the first image byte.
    pub base: u32,
    /// Stock function entries with their sizes (size 0: entry only).
    pub functions: BTreeMap<u32, u32>,
    /// Every known stock function with its size (0: unknown): where code is, not what may be called.
    pub bounds: BTreeMap<u32, u32>,
    /// Stock names (without `stock_`) to addresses.
    pub names: BTreeMap<String, u32>,
    /// `(mnemonic, length)` of the allowed instructions.
    pub allowed: BTreeSet<(String, usize)>,
    /// The policy file.
    pub policy: Value,
    /// The interrupt register file.
    pub irq: Value,
    /// The patch description, or `Null`.
    pub desc: Value,
    /// Extra code entry points in our region (they only make the check stricter).
    pub roots: Vec<u32>,
}

/// The member of a JSON object, `Null` when there is none.
pub(crate) fn field<'a>(v: &'a Value, key: &str) -> &'a Value {
    v.get(key).unwrap_or(&Value::Null)
}

/// A number in JSON, as a number or as a `0x` string.
pub(crate) fn number(v: &Value) -> Option<u32> {
    match v {
        Value::Number(n) => n.as_u64().and_then(|n| u32::try_from(n).ok()),
        Value::String(s) => u32::from_str_radix(s.strip_prefix("0x").unwrap_or(s), 16).ok(),
        _ => None,
    }
}

/// An array of numbers or number strings.
pub(crate) fn numbers(v: &Value) -> Vec<u32> {
    v.as_array().map(|a| a.iter().filter_map(number).collect()).unwrap_or_default()
}

fn read(path: &Path) -> Result<String, String> {
    fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))
}

/// Parses a JSON file.
///
/// # Errors
/// The file cannot be read or is not JSON.
pub fn json(path: &Path) -> Result<Value, String> {
    serde_json::from_str(&read(path)?).map_err(|e| format!("{}: {e}", path.display()))
}

impl Input {
    /// Adds the functions and names of a stock symbol table (`name address kind confidence size ...`, tab separated).
    ///
    /// # Errors
    /// The file cannot be read.
    pub fn add_symbols(&mut self, tsv: &Path) -> Result<(), String> {
        for line in read(tsv)?.lines().skip(1) {
            let mut f = line.split('\t');
            let (Some(name), Some(addr), Some(kind)) = (f.next(), f.next(), f.next()) else { continue };
            let Some(addr) = number(&Value::from(addr)) else { continue };
            let size = f.nth(1).and_then(|s| s.parse::<u32>().ok()).unwrap_or(0);
            self.names.insert(name.trim_start_matches("stock_").to_owned(), addr);
            if kind == "func" {
                self.functions.insert(addr, size);
                self.bounds.entry(addr).or_insert(size);
            }
        }
        Ok(())
    }

    /// Adds the C library entries of a linker script of `PROVIDE(name = 0x...);` lines.
    ///
    /// # Errors
    /// The file cannot be read.
    pub fn add_runtime(&mut self, ld: &Path) -> Result<(), String> {
        for line in read(ld)?.lines() {
            let Some(body) = line.trim().strip_prefix("PROVIDE(").and_then(|l| l.strip_suffix(");")) else { continue };
            let Some((name, addr)) = body.split_once('=') else { continue };
            if let Some(addr) = number(&Value::from(addr.trim())) {
                self.names.insert(name.trim().to_owned(), addr);
                self.functions.entry(addr).or_insert(0);
                self.bounds.entry(addr).or_insert(0);
            }
        }
        Ok(())
    }

    /// Adds function bounds from the function index (`address size ...`), moved by the policy's `index_shift`.
    ///
    /// # Errors
    /// The file cannot be read.
    pub fn add_index(&mut self, tsv: &Path) -> Result<(), String> {
        let shift = number(field(&self.policy, "index_shift")).unwrap_or(0);
        for line in read(tsv)?.lines().skip(1) {
            let mut f = line.split('\t');
            let (Some(addr), Some(size)) = (f.next(), f.next()) else { continue };
            let Some(addr) = number(&Value::from(addr)) else { continue };
            self.bounds.insert(addr + shift, size.parse().unwrap_or(0));
        }
        Ok(())
    }

    /// Takes the allowed instruction list from the confidence table: the policy's tiers, without banned forms.
    ///
    /// # Errors
    /// The file cannot be read, or nothing is allowed.
    pub fn add_confidence(&mut self, table: &Path) -> Result<(), String> {
        let tiers: Vec<&str> = field(&self.policy, "tiers")
            .as_array()
            .map(|a| a.iter().filter_map(Value::as_str).collect())
            .unwrap_or_default();
        for form in field(&json(table)?, "forms").as_array().into_iter().flatten() {
            // T0 and T1 are per board; the higher tiers are not.
            let board = field(&self.policy, "board").as_str().unwrap_or("");
            let tier = field(field(form, "boards"), board).as_str().or_else(|| field(form, "tier").as_str());
            if !field(form, "ban").is_null() || !tier.is_some_and(|t| tiers.contains(&t)) {
                continue;
            }
            if let (Some(m), Some(n)) = (field(form, "mnemonic").as_str(), field(form, "length").as_u64()) {
                self.allowed.insert((m.to_owned(), usize::try_from(n).unwrap_or(0)));
            }
        }
        if self.allowed.is_empty() {
            return Err(format!("{}: no instruction is allowed by the policy's tiers", table.display()));
        }
        Ok(())
    }
}
