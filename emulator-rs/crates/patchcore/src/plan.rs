//! From a description to stubs and hooks (`patch.Build`).

use crate::stock::{Stock, check_landing, displaced, field};
use crate::text::{self, squash};
use crate::{APP_BASE, Refused, Result, refuse, tools::Tools};
use serde_json::Value;
use std::path::PathBuf;

/// `gen_stock.TYPES.values()`: words that are types, not parameter names.
const TYPES: [&str; 18] = [
    "uint8_t", "uint16_t", "uint32_t", "uint64_t", "int8_t", "int16_t", "int32_t", "char", "int", "unsigned", "void",
    "const", "signed", "short", "long", "size_t", "float", "double",
];

/// A separately assembled piece at the start of the cave.
#[derive(Debug)]
pub struct Stub {
    /// Section and file name.
    pub stem: String,
    /// Its object.
    pub obj: PathBuf,
    /// Section size.
    pub size: i64,
}

/// One place of the application that changes.
#[derive(Debug, Clone)]
pub struct Hook {
    /// Run-time address.
    pub addr: i64,
    /// Bytes replaced.
    pub n: i64,
    /// Symbol jumped to.
    pub target: Option<String>,
    /// Object of code written in place.
    pub inline: Option<PathBuf>,
    /// `replace`, `wrap`, `wrap-around`, `site` or `in-place`.
    pub kind: &'static str,
    /// Name.
    pub name: String,
}

/// Set or replace a key, keeping the order of first insertion.
pub fn upsert<K: PartialEq, V>(map: &mut Vec<(K, V)>, key: K, value: V) {
    match map.iter_mut().find(|(k, _)| *k == key) {
        Some(slot) => slot.1 = value,
        None => map.push((key, value)),
    }
}

/// The state of one build.
#[derive(Debug)]
pub struct Build<'a> {
    /// The tools.
    pub tools: &'a Tools,
    /// The stock application.
    pub stock: &'a Stock,
    /// Output directory.
    pub out: PathBuf,
    /// The description.
    pub desc: &'a Value,
    /// Start of the code.
    pub cave: i64,
    /// Stubs in link order.
    pub stubs: Vec<Stub>,
    /// Hooks.
    pub hooks: Vec<Hook>,
    /// Linker symbols.
    pub defs: Vec<(String, i64)>,
    /// Patched function entry to size.
    pub targets: Vec<(i64, i64)>,
    /// Patched function entry to return type (empty: unknown).
    pub rets: Vec<(i64, String)>,
}

/// The string under `key`, when present and not empty.
#[must_use]
pub fn text_of<'a>(v: &'a Value, key: &str) -> Option<&'a str> {
    v.get(key).and_then(Value::as_str).filter(|s| !s.is_empty())
}

fn need<'a>(v: &'a Value, key: &str) -> Result<&'a str> {
    v.get(key).and_then(Value::as_str).ok_or_else(|| Refused(format!("missing '{key}'")))
}

/// The list under `key`.
#[must_use]
pub fn list<'a>(v: &'a Value, key: &str) -> &'a [Value] {
    v.get(key).and_then(Value::as_array).map_or(&[], Vec::as_slice)
}

impl Build<'_> {
    /// Assemble `body` as the next stub.
    ///
    /// # Errors
    /// When the assembler refuses it.
    pub fn add_stub(&mut self, stem: &str, body: &str) -> Result<()> {
        let (obj, size) = self.tools.assemble(body, &self.out, stem)?;
        self.stubs.push(Stub { stem: stem.to_owned(), obj, size });
        Ok(())
    }

    /// `(return type, params)` from the description or the stock table.
    ///
    /// # Errors
    /// Without a prototype.
    pub fn prototype(&self, reference: &Value, given: Option<&Value>) -> Result<(String, Vec<(String, String)>)> {
        let shown = reference.as_str().map_or_else(|| reference.to_string(), str::to_owned);
        let key = shown.strip_prefix("stock_").unwrap_or(&shown);
        let row = self.stock.syms.get(key);
        let proto = given
            .and_then(Value::as_str)
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| row.map_or("", |r| field(r, "prototype")));
        text::split_prototype(proto, &TYPES).ok_or_else(|| {
            Refused(format!(
                "{shown}: no prototype with evidence; give `proto = \"RET (type name, ...)\"` in the description"
            ))
        })
    }

    fn ret_of(&self, function: &Value, proto: Option<&Value>) -> String {
        self.prototype(function, proto).map(|p| p.0).unwrap_or_default()
    }

    fn label(reference: &Value, entry: i64) -> String {
        match reference.as_str() {
            Some(s) => s.strip_prefix("stock_").unwrap_or(s).to_owned(),
            None => format!("fn_{entry:x}"),
        }
    }

    /// Trampoline at a function entry to `symbol`, and `orig_<name>` when the displaced
    /// instructions can move.
    fn function_hook(&mut self, reference: &Value, symbol: &str, kind: &'static str) -> Result<()> {
        let entry = self.stock.address(reference)?;
        let (a, size) = self.stock.containing(entry)?;
        if a != entry {
            let shown = reference.as_str().map_or_else(|| reference.to_string(), str::to_owned);
            refuse!("{shown}: {entry:#x} is not a function entry");
        }
        let code = self.stock.decode(self.tools, entry, size)?;
        let ins = displaced(&code, entry, entry, 4)?;
        let n: i64 = ins.iter().map(|c| c.len).sum();
        check_landing(&code, entry, entry, n)?;
        let name = Self::label(reference, entry);
        if !ins.iter().any(|c| text::is_pc_relative(&c.op)) {
            let start = usize::try_from(entry - APP_BASE).unwrap_or(usize::MAX);
            let end = start.saturating_add(usize::try_from(n).unwrap_or(0));
            let raw = self.stock.app.get(start..end).unwrap_or_default();
            let bytes = raw.iter().map(|b| format!("{b:#x}")).collect::<Vec<_>>().join(", ");
            let body = format!(
                "\t.globl orig_{name}\n\t.type orig_{name},@function\norig_{name}:\n\t.byte {bytes}\n\tbg.j __ret_{entry:x}\n\t.size orig_{name}, .-orig_{name}\n"
            );
            upsert(&mut self.defs, format!("__ret_{entry:x}"), entry + n);
            self.add_stub(&format!("orig_{name}"), &body)?;
        }
        self.hooks.push(Hook { addr: entry, n, target: Some(symbol.to_owned()), inline: None, kind, name });
        upsert(&mut self.targets, entry, size);
        Ok(())
    }

    /// One `[[instructions]]` table.
    fn site_hook(&mut self, i: usize, p: &Value) -> Result<()> {
        let Some(at) = p.get("at").and_then(Value::as_i64) else { refuse!("missing 'at'") };
        let (entry, size) = self.stock.containing(at)?;
        let code = self.stock.decode(self.tools, entry, size)?;
        let want = text::expect_lines(need(p, "expect")?);
        let Some(start) = code.iter().position(|c| c.addr == at) else {
            refuse!("{at:#x} is not an instruction boundary");
        };
        let old: Vec<_> = code.iter().skip(start).take(want.len()).collect();
        if old.iter().map(|c| squash(&format!("{}{}", c.op, c.args))).ne(want.iter().cloned()) {
            let have = old.iter().map(|c| format!("'{} {}'", c.op, c.args)).collect::<Vec<_>>();
            let want = want.iter().map(|w| format!("'{w}'")).collect::<Vec<_>>();
            refuse!("{at:#x}: stock has [{}], the description expects [{}]", have.join(", "), want.join(", "));
        }
        let n: i64 = old.iter().map(|c| c.len).sum();
        let asm = need(p, "asm")?.trim_end();
        let (_, asm_size) = self.tools.assemble(&format!("{asm}\n"), &self.out, &format!("probe{i}"))?;
        upsert(&mut self.targets, entry, size);
        let name = self.stock.index.get(&entry).map_or("", |r| field(r, "name")).to_owned();
        let ret = self.ret_of(&Value::String(name), None);
        if !ret.is_empty() && !self.rets.iter().any(|(k, _)| *k == entry) {
            self.rets.push((entry, ret));
        }
        if asm_size <= n && n - asm_size != 1 {
            check_landing(&code, entry, at, n)?;
            let fill = filler(n - asm_size);
            let (body, got) = self.tools.assemble(&format!("{asm}\n{fill}"), &self.out, &format!("inline{i}"))?;
            if got != n {
                refuse!("{at:#x}: in-place code is {got} bytes, {n} wanted");
            }
            self.hooks.push(Hook {
                addr: at,
                n,
                target: None,
                inline: Some(body),
                kind: "in-place",
                name: format!("site_{at:x}"),
            });
            return Ok(());
        }
        if n < 4 {
            refuse!(
                "{at:#x}: replaced instructions are {n} bytes; a jump to the cave needs 4 (include the next instruction in `expect` and repeat it in `asm`)"
            );
        }
        check_landing(&code, entry, at, n)?;
        let sym = format!("site_{at:x}");
        upsert(&mut self.defs, format!("__ret_{at:x}"), at + n);
        self.add_stub(
            &sym,
            &format!(
                "\t.globl {sym}\n\t.type {sym},@function\n{sym}:\n{asm}\n\tbg.j __ret_{at:x}\n\t.size {sym}, .-{sym}\n"
            ),
        )?;
        self.hooks.push(Hook { addr: at, n, target: Some(sym.clone()), inline: None, kind: "site", name: sym });
        Ok(())
    }

    fn wrap(&mut self, w: &Value, glue: &mut Vec<String>) -> Result<()> {
        let Some(function) = w.get("function") else { refuse!("missing 'function'") };
        let entry = self.stock.address(function)?;
        let name = Self::label(function, entry);
        let (before, after) = (text_of(w, "before"), text_of(w, "after"));
        if let Some(around) = text_of(w, "around") {
            if before.is_some() || after.is_some() {
                refuse!("a wrap has either `around` or `before`/`after`");
            }
            self.function_hook(function, around, "wrap-around")?;
        } else {
            if before.is_none() && after.is_none() {
                refuse!("a wrap needs `before`, `after` or `around`");
            }
            let (ret, params) = self.prototype(function, w.get("proto"))?;
            glue.push(text::glue(&name, &ret, &params, before, after));
            self.function_hook(function, &format!("__wrap_{name}"), "wrap")?;
            let orig = format!("orig_{name}");
            if !self.stubs.iter().any(|s| s.stem == orig) {
                refuse!("{name}: its first instructions are pc-relative, it cannot be wrapped (use replace)");
            }
        }
        let ret = self.ret_of(function, w.get("proto"));
        upsert(&mut self.rets, entry, ret);
        Ok(())
    }

    /// Hooks, stubs and compiled objects. The call-shape check of `shapes.py` is not done here.
    ///
    /// # Errors
    /// For every refusal of `patch.py` except call shapes.
    pub fn build(&mut self, dir: &std::path::Path) -> Result<Vec<PathBuf>> {
        let desc = self.desc;
        let extra: Vec<String> = list(desc, "cflags").iter().filter_map(Value::as_str).map(str::to_owned).collect();
        let mut sources: Vec<PathBuf> =
            list(desc, "sources").iter().filter_map(Value::as_str).map(|s| dir.join(s)).collect();
        let mut glue = vec!["#include <stddef.h>".to_owned(), "#include <stdint.h>".to_owned(), String::new()];
        for r in list(desc, "replace") {
            let Some(function) = r.get("function") else { refuse!("missing 'function'") };
            self.function_hook(function, need(r, "with")?, "replace")?;
            let (entry, ret) = (self.stock.address(function)?, self.ret_of(function, r.get("proto")));
            upsert(&mut self.rets, entry, ret);
        }
        for w in list(desc, "wrap") {
            self.wrap(w, &mut glue)?;
        }
        for (i, p) in list(desc, "instructions").iter().enumerate() {
            self.site_hook(i, p)?;
        }
        if self.hooks.is_empty() {
            refuse!("the description patches nothing");
        }
        if glue.len() > 3 {
            let path = self.out.join("glue.c");
            std::fs::write(&path, glue.join("\n"))?;
            sources.push(path);
        }
        sources.iter().map(|s| self.tools.compile(s, &self.out, &extra, dir)).collect()
    }
}

/// Executed filler of `gap` bytes: one 3-byte no-effect instruction for an odd gap, 2-byte ones.
#[must_use]
pub fn filler(gap: i64) -> String {
    let odd = gap.rem_euclid(2);
    let twos = usize::try_from((gap - 3 * odd).div_euclid(2)).unwrap_or(0);
    let three = if odd == 1 { "\tbn.ori r3,r3,0x0\n" } else { "" };
    format!("{three}{}", "\tbt.mov r3,r3\n".repeat(twos))
}
