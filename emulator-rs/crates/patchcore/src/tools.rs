//! The external tools: the private copies in `.mstarfw/patchkit/bin`.

use crate::text::{self, Insn};
use crate::{BOARD, Refused, Result, refuse};
use std::path::{Path, PathBuf};
use std::process::Command;

const CFLAGS: [&str; 19] = [
    "-target",
    "aeon-unknown-elf",
    "-maeon-board=dell-up2718q",
    "-ffreestanding",
    "-fno-builtin",
    "-fno-unwind-tables",
    "-fno-asynchronous-unwind-tables",
    "-fno-vectorize",
    "-fno-slp-vectorize",
    "-fno-stack-protector",
    "-fno-pic",
    "-fdiscard-value-names",
    "-ffunction-sections",
    "-fdata-sections",
    "-gline-tables-only",
    "-fno-jump-tables",
    "-fno-strict-aliasing",
    "-Wall",
    "-Werror=implicit-function-declaration",
];

/// Where the tools are and where they run.
#[derive(Debug, Clone)]
pub struct Tools {
    /// Repository root, the working directory of every tool.
    pub root: PathBuf,
}

impl Tools {
    fn work(&self) -> PathBuf {
        self.root.join(".mstarfw/patchkit")
    }

    /// Run a tool and return its standard output.
    ///
    /// # Errors
    /// When it is missing or fails.
    pub fn run(&self, name: &str, args: &[&dyn AsRef<std::ffi::OsStr>]) -> Result<String> {
        let exe = self.work().join("bin").join(name);
        if !exe.is_file() {
            refuse!(".mstarfw/patchkit/bin/{name} is missing: run patch.py --setup");
        }
        let r = Command::new(exe).args(args.iter().map(AsRef::as_ref)).current_dir(&self.root).output()?;
        if !r.status.success() {
            let err = if r.stderr.is_empty() { &r.stdout } else { &r.stderr };
            let err = String::from_utf8_lossy(err);
            let err = err.trim();
            let skip = err.chars().count().saturating_sub(2000);
            refuse!("{name} failed:\n{}", err.chars().skip(skip).collect::<String>());
        }
        String::from_utf8(r.stdout).map_err(|e| Refused(e.to_string()))
    }

    /// `emu decode`.
    ///
    /// # Errors
    /// When the decoder fails.
    pub fn decode(&self, image: &Path, offset: i64, pc: i64, count: i64) -> Result<Vec<Insn>> {
        let (off, pc, count) = (format!("{offset:#x}"), format!("{pc:#x}"), count.to_string());
        let txt = self.run("emu", &[&"decode", &image, &"--offset", &off, &"--pc", &pc, &"--count", &count])?;
        Ok(text::parse_decode(&txt))
    }

    /// Refuse an object with a branch to a number.
    ///
    /// # Errors
    /// As described.
    pub fn check_branches(&self, obj: &Path, source: &Path) -> Result<()> {
        let dump = self.run("llvm-objdump", &[&"-r", &"-d", &obj])?;
        let bad = text::unrelocated_branches(&dump);
        if !bad.is_empty() {
            let name = source.file_name().unwrap_or_default().to_string_lossy().into_owned();
            let list = bad.iter().take(3).cloned().collect::<Vec<_>>().join("; ");
            refuse!(
                "{name}: a branch target is a number, which is taken from the start of the code and not as an address: {list}. Name the target: a stock_ name, a label, or `.set name, 0x...` (a compiler that relocates absolute symbols is needed for the last)"
            );
        }
        Ok(())
    }

    /// Compile one source into `out`.
    ///
    /// # Errors
    /// When the compiler fails or the object has a bad branch.
    pub fn compile(&self, src: &Path, out: &Path, extra: &[String], include: &Path) -> Result<PathBuf> {
        let stem = src.file_stem().unwrap_or_default().to_string_lossy();
        let obj = out.join(format!("{stem}.o"));
        let resources = self.work().join("lib/clang/23");
        let stock = self.root.join("compiler/patchkit/stock");
        let mut args: Vec<&dyn AsRef<std::ffi::OsStr>> = Vec::new();
        args.extend(CFLAGS.iter().map(|f| f as &dyn AsRef<std::ffi::OsStr>));
        args.extend([&"-resource-dir" as &dyn AsRef<std::ffi::OsStr>, &resources]);
        args.extend([&"-I" as &dyn AsRef<std::ffi::OsStr>, &stock, &"-I", &include, &"-Os"]);
        if src.extension().is_some_and(|e| e == "ll") {
            args.extend([&"-Xclang" as &dyn AsRef<std::ffi::OsStr>, &"-disable-llvm-passes"]);
        }
        args.extend(extra.iter().map(|f| f as &dyn AsRef<std::ffi::OsStr>));
        args.extend([&"-c" as &dyn AsRef<std::ffi::OsStr>, &src, &"-o", &obj]);
        self.run("clang-23", &args)?;
        self.check_branches(&obj, src)?;
        Ok(obj)
    }

    /// One stub in its own section; returns the object and the section size.
    ///
    /// # Errors
    /// When the assembler fails or the stub has a bad branch.
    pub fn assemble(&self, body: &str, out: &Path, stem: &str) -> Result<(PathBuf, i64)> {
        let (s, obj) = (out.join(format!("{stem}.s")), out.join(format!("{stem}.o")));
        std::fs::write(&s, format!("\t.section .stub.{stem},\"ax\",@progbits\n{body}"))?;
        let board = format!("-aeon-board={BOARD}");
        self.run("llvm-mc", &[&"-triple=aeon-unknown-elf", &board, &"-filetype=obj", &s, &"-o", &obj])?;
        self.check_branches(&obj, &s)?;
        let dump = self.run("llvm-objdump", &[&"-h", &obj])?;
        let Some(size) = section_size(&dump, &format!(".stub.{stem}")) else {
            refuse!("{stem}: no section size");
        };
        Ok((obj, size))
    }
}

/// The hex size after a section name in `llvm-objdump -h`.
#[must_use]
pub fn section_size(dump: &str, section: &str) -> Option<i64> {
    dump.lines().find_map(|l| {
        let mut words = l.split_whitespace().skip_while(|w| *w != section);
        words.next()?;
        i64::from_str_radix(words.next()?, 16).ok()
    })
}
