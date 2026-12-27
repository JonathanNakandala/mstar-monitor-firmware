//! The pure text rules of `patch.py`: tool output parsing, prototypes, glue and the barred words.

/// One decoded instruction.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Insn {
    /// Run-time address.
    pub addr: i64,
    /// Length in bytes.
    pub len: i64,
    /// Mnemonic.
    pub op: String,
    /// Operand text.
    pub args: String,
}

fn is_word(c: char) -> bool {
    c.is_alphanumeric() || c == '_'
}

fn is_hex(s: &str) -> bool {
    !s.is_empty() && s.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

/// The first whitespace-separated token and the rest, left-trimmed.
fn token(s: &str) -> (&str, &str) {
    let end = s.find(char::is_whitespace).unwrap_or(s.len());
    let (a, b) = s.split_at(end);
    (a, b.trim_start())
}

/// The lines of `emu decode`: `0xADDR BYTES op args`.
#[must_use]
pub fn parse_decode(txt: &str) -> Vec<Insn> {
    txt.lines()
        .filter_map(|line| {
            if !line.starts_with("0x") {
                return None;
            }
            let (addr, rest) = token(line);
            let (bytes, rest) = token(rest);
            let (op, args) = token(rest);
            let digits = addr.strip_prefix("0x").filter(|d| is_hex(d))?;
            if !is_hex(bytes) || op.is_empty() {
                return None;
            }
            Some(Insn {
                addr: i64::from_str_radix(digits, 16).ok()?,
                len: i64::try_from(bytes.len() / 2).ok()?,
                op: op.to_owned(),
                args: args.trim().to_owned(),
            })
        })
        .collect()
}

/// The part of a mnemonic after the first dot (all of it without one).
#[must_use]
pub fn tail(op: &str) -> &str {
    op.split_once('.').map_or(op, |(_, t)| t)
}

/// A jump or branch whose operand is a target address.
#[must_use]
pub fn is_pc_relative(op: &str) -> bool {
    let t = tail(op);
    matches!(t, "j" | "jal") || (t.starts_with('b') && !t.starts_with("bitrev"))
}

/// The target of a pc-relative instruction.
#[must_use]
pub fn branch_target(op: &str, args: &str) -> Option<i64> {
    if !is_pc_relative(op) {
        return None;
    }
    let last = args.rsplit(',').next()?;
    let digits = last.strip_prefix("0x").unwrap_or(last);
    is_hex(digits).then(|| i64::from_str_radix(digits, 16).ok())?
}

/// The destination register, None for stores, branches, jumps and compares.
#[must_use]
pub fn written_register(op: &str, args: &str) -> Option<i64> {
    let t = tail(op);
    let none = ["jr", "jalr", "sw", "sh", "sb", "nop", "mtspr"];
    if is_pc_relative(op) || none.contains(&t) || t.starts_with("sf") {
        return None;
    }
    let rest = args.strip_prefix('r')?;
    let end = rest.find(|c: char| !c.is_ascii_digit()).unwrap_or(rest.len());
    let (digits, after) = rest.split_at(end);
    if after.starts_with(is_word) {
        return None;
    }
    digits.parse().ok()
}

fn is_branch_mnemonic(op: &str) -> bool {
    const TAILS: [&str; 16] = [
        "j", "jal", "bf", "bnf", "beq", "beqi", "bne", "bnei", "bgts", "bgtsi", "bles", "blesi", "bgtu", "bgtui",
        "bleu", "bleui",
    ];
    op.split_once('.').is_some_and(|(p, t)| !p.is_empty() && p.chars().all(is_word) && TAILS.contains(&t))
}

/// `(offset, mnemonic, operands)` of an instruction line of `llvm-objdump -r -d`.
fn object_insn(line: &str) -> Option<(&str, &str, &str)> {
    let (off, rest) = line.trim_start().split_once(':')?;
    if !is_hex(off) || !rest.starts_with(char::is_whitespace) {
        return None;
    }
    let mut rest = rest.trim_start();
    let mut last = None;
    while let Some((pair, after)) = rest.split_at_checked(3) {
        if !(pair.ends_with(' ') && is_hex(pair.trim_end()) && pair.trim_end().len() == 2) {
            break;
        }
        last = Some(rest);
        rest = after;
    }
    last?;
    let (op, args) = token(rest.trim_start());
    (!op.is_empty()).then_some((off, op, args))
}

fn is_pcrel_reloc(line: &str) -> bool {
    line.trim_start().split_once(':').is_some_and(|(a, b)| is_hex(a) && b.trim_start().starts_with("R_AEON_PCREL"))
}

/// The branches of an object dump that no pc-relative relocation follows.
#[must_use]
pub fn unrelocated_branches(dump: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut pending: Option<String> = None;
    for line in dump.lines().chain(["Disassembly"]) {
        let m = object_insn(line);
        if m.is_some() || line.starts_with("Disassembly") {
            out.extend(pending.take());
            pending = m
                .filter(|(_, op, _)| is_branch_mnemonic(op))
                .map(|(off, op, args)| format!("{op} {} at offset 0x{off}", args.trim()));
        } else if is_pcrel_reloc(line) {
            pending = None;
        }
    }
    out
}

/// `(address, size, type letter, name)` of an `llvm-nm` line with a size.
#[must_use]
pub fn nm_line(line: &str) -> Option<(i64, i64, char, &str)> {
    let mut f = line.split(' ');
    let (a, s, t, name) = (f.next()?, f.next()?, f.next()?, f.next()?);
    let mut kind = t.chars();
    let k = kind.next()?;
    let clean = f.next().is_none() && kind.next().is_none() && !name.is_empty();
    if !(clean && is_hex(a) && is_hex(s) && !name.contains(char::is_whitespace)) {
        return None;
    }
    let num = |v| i64::from_str_radix(v, 16).ok();
    Some((num(a)?, num(s)?, k, name))
}

/// `(return type, [(type, name)])` of `"RET (params)"`; `types` are the words that are not names.
#[must_use]
pub fn split_prototype(text: &str, types: &[&str]) -> Option<(String, Vec<(String, String)>)> {
    let (ret, rest) = text.trim().split_once('(')?;
    let inner = rest.strip_suffix(')')?.trim();
    let mut params = Vec::new();
    if !matches!(inner, "" | "void") {
        for (i, p) in inner.split(',').enumerate() {
            let t = p.trim();
            let cut = t.rfind(|c: char| !(c.is_ascii_alphanumeric() || c == '_'));
            let named = cut.and_then(|k| t.split_at_checked(k + 1));
            match named {
                Some((ty, name))
                    if (ty.ends_with(char::is_whitespace) || ty.ends_with('*'))
                        && name.starts_with(|c: char| c.is_ascii_alphabetic() || c == '_')
                        && !types.contains(&name) =>
                {
                    params.push((ty.trim().to_owned(), name.to_owned()));
                }
                _ => params.push((t.to_owned(), format!("a{i}"))),
            }
        }
    }
    Some((ret.trim().to_owned(), params))
}

/// C wrapper of a `before`/`after` wrap.
#[must_use]
pub fn glue(name: &str, ret: &str, params: &[(String, String)], before: Option<&str>, after: Option<&str>) -> String {
    let mut decl = params.iter().map(|(t, n)| format!("{t} {n}")).collect::<Vec<_>>().join(", ");
    if decl.is_empty() {
        "void".clone_into(&mut decl);
    }
    let names: Vec<&str> = params.iter().map(|(_, n)| n.as_str()).collect();
    let args = names.join(", ");
    let mut lines = vec![format!("{ret} orig_{name}({decl});")];
    if let Some(b) = before {
        lines.push(format!("void {b}({decl});"));
    }
    if let Some(a) = after {
        lines.push(if ret == "void" {
            format!("void {a}({decl});")
        } else {
            let mut all = vec![format!("{ret} result")];
            all.extend(params.iter().map(|(t, n)| format!("{t} {n}")));
            format!("{ret} {a}({});", all.join(", "))
        });
    }
    lines.push(format!("{ret} __wrap_{name}({decl}) {{"));
    if let Some(b) = before {
        lines.push(format!("    {b}({args});"));
    }
    let call = format!("orig_{name}({args})");
    let ret_kw = if ret == "void" { "" } else { "return " };
    match after {
        None => lines.push(format!("    {ret_kw}{call};")),
        Some(a) if ret == "void" => {
            lines.extend([format!("    {call};"), format!("    {a}({args});")]);
        }
        Some(a) => {
            let mut all = vec![call.as_str()];
            all.extend(&names);
            lines.push(format!("    return {a}({});", all.join(", ")));
        }
    }
    lines.join("\n") + "\n}\n"
}

/// Instruction text without whitespace, lower case, as `expect` is compared.
#[must_use]
pub fn squash(s: &str) -> String {
    s.to_lowercase().split_whitespace().collect()
}

/// The `expect` lines of an instruction patch.
#[must_use]
pub fn expect_lines(expect: &str) -> Vec<String> {
    expect.split(['\n', ';']).filter(|x| !x.trim().is_empty()).map(squash).collect()
}
