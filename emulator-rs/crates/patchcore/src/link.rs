//! The cave linker script, symbol placement and the link itself.

use crate::plan::{Build, upsert};
use crate::text::nm_line;
use crate::{CAVE_END, Refused, Result, refuse};
use std::fmt::Write as _;
use std::path::{Path, PathBuf};

/// The linked cave.
#[derive(Debug, Default)]
pub struct Linked {
    /// Its bytes.
    pub code: Vec<u8>,
    /// Symbols inside the cave: name, (address, size), in `llvm-nm` order.
    pub syms: Vec<(String, (i64, i64))>,
    /// Code symbols.
    pub text: Vec<String>,
}

fn file_name(p: &Path) -> String {
    p.file_name().unwrap_or_default().to_string_lossy().into_owned()
}

/// Object file name and size of a hook target.
pub type Where = (String, (String, i64));

/// The script of `cave.ld` and the address each hook target must land on.
///
/// # Errors
/// When a hook target is not defined by the objects.
pub fn script(
    b: &Build<'_>,
    stock_ld: &str,
    runtime_ld: &str,
    objs: &[PathBuf],
    wheres: &[Where],
) -> Result<(String, Vec<(String, i64)>)> {
    let mut lines = vec![stock_ld.to_owned(), runtime_ld.to_owned()];
    lines.extend(b.defs.iter().map(|(k, v)| format!("{k} = {v:#x};")));
    lines.extend(["SECTIONS {".to_owned(), format!("  . = {:#x};", b.cave), "  .text : SUBALIGN(1) {".to_owned()]);
    let mut cur = b.cave;
    for s in &b.stubs {
        lines.push(format!("    KEEP(*{}(.stub.{}))", file_name(&s.obj), s.stem));
        cur += s.size;
    }
    let mut placed: Vec<(String, i64)> = Vec::new();
    for h in &b.hooks {
        if h.kind == "site" || h.inline.is_some() {
            continue;
        }
        let sym = h.target.as_deref().unwrap_or_default();
        let Some((_, (obj, size))) = wheres.iter().find(|(s, _)| s == sym) else {
            refuse!("{sym} is not defined (as a global function) by the C sources");
        };
        if placed.iter().any(|(s, _)| s == sym) {
            continue;
        }
        lines.push(format!("    KEEP(*{obj}(.text.{sym}))"));
        placed.push((sym.to_owned(), cur));
        cur += size;
    }
    lines.extend(objs.iter().map(|o| format!("    KEEP(*{}(.text .text.*))", file_name(o))));
    lines.extend(
        [
            "    *(.text .text.*)",
            "  }",
            "  .rodata : ALIGN(4) { *(.rodata .rodata.*) }",
            "  .data : ALIGN(4) { *(.data .data.*) *(.bss .bss.* COMMON) . = ALIGN(4); BYTE(0) }",
            "  __cave_end = .;",
            "  /DISCARD/ : { *(.comment) *(.note.GNU-stack) }",
            "}",
        ]
        .map(str::to_owned),
    );
    let mut text = lines.join("\n");
    _ = writeln!(text);
    Ok((text, placed))
}

fn defined(b: &Build<'_>, objs: &[PathBuf]) -> Result<Vec<Where>> {
    let mut out = Vec::new();
    for o in objs {
        let txt = b.tools.run("llvm-nm", &[&"-S", &"--defined-only", &o])?;
        for (_, size, kind, name) in txt.lines().filter_map(nm_line) {
            if matches!(kind, 'T' | 't') {
                upsert(&mut out, name.to_owned(), (file_name(o), size));
            }
        }
    }
    Ok(out)
}

/// Link the cave; compile our runtime and retry when a helper stock lacks is needed.
///
/// # Errors
/// When the linker fails or a symbol lands elsewhere.
pub fn link(b: &Build<'_>, objs: &[PathBuf]) -> Result<Linked> {
    let root = &b.tools.root;
    let stock_ld = std::fs::read_to_string(root.join("compiler/patchkit/stock/stock_up2718q.ld"))?;
    let runtime = std::fs::read_to_string(root.join("compiler/patchkit/stock_runtime.ld"))?;
    let (text, placed) = script(b, &stock_ld, &runtime, objs, &defined(b, objs)?)?;
    let (ld, elf, bin) = (b.out.join("cave.ld"), b.out.join("cave.elf"), b.out.join("cave.bin"));
    std::fs::write(&ld, text)?;
    let mut all: Vec<PathBuf> = b.stubs.iter().map(|s| s.obj.clone()).chain(objs.iter().cloned()).collect();
    for attempt in 0..2 {
        if all.is_empty() {
            std::fs::write(&bin, [])?;
            break;
        }
        match run_lld(b, &ld, &elf, &bin, &all, attempt == 1) {
            Ok(()) => break,
            Err(Refused(m)) if attempt == 0 && m.contains("undefined symbol: __") => {
                let rt = root.join("compiler/runtime/aeon_rt.ll");
                let dir = rt.parent().unwrap_or(root).to_owned();
                all.push(b.tools.compile(&rt, &b.out, &[], &dir)?);
            }
            Err(e) => return Err(e),
        }
    }
    let mut out = Linked::default();
    if !all.is_empty() {
        out.code = emu_core::dump::read(&bin)?;
        let txt = b.tools.run("llvm-nm", &[&"--print-size", &"--defined-only", &elf])?;
        read_symbols(&txt, b.cave, &mut out);
    }
    for (sym, addr) in placed {
        let got = out.syms.iter().find(|(s, _)| *s == sym).map(|s| s.1.0);
        if got != Some(addr) {
            refuse!("{sym} landed at {:#x}, expected {addr:#x}", got.unwrap_or(0));
        }
    }
    Ok(out)
}

/// The cave symbols and code symbols of the linked ELF's `llvm-nm` text.
pub fn read_symbols(txt: &str, cave: i64, out: &mut Linked) {
    for line in txt.lines() {
        if let Some((addr, size, kind, name)) = nm_line(line)
            && "TtDdBbRr".contains(kind)
            && (cave..CAVE_END).contains(&addr)
        {
            upsert(&mut out.syms, name.to_owned(), (addr, size));
        }
        let mut words = line.rsplitn(3, ' ');
        if let (Some(name), Some("T" | "t"), Some(_)) = (words.next(), words.next(), words.next()) {
            out.text.push(name.to_owned());
        }
    }
}

fn run_lld(b: &Build<'_>, ld: &Path, elf: &Path, bin: &Path, objs: &[PathBuf], gc: bool) -> Result<()> {
    for (out, binary) in [(elf, false), (bin, true)] {
        let mut args: Vec<&dyn AsRef<std::ffi::OsStr>> =
            vec![&"-flavor", &"gnu", &"-m", &"aeonelf", &"-nostdlib", &"-e", &"0", &"-T", &ld];
        if gc {
            args.push(&"--gc-sections");
        }
        if binary {
            args.push(&"--oformat=binary");
        }
        args.extend([&"-o" as &dyn AsRef<std::ffi::OsStr>, &out]);
        args.extend(objs.iter().map(|o| o as &dyn AsRef<std::ffi::OsStr>));
        b.tools.run("lld", &args)?;
    }
    Ok(())
}
