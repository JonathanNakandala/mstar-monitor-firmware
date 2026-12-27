//! Function class determination, fail closed: `mmio` when the function touches an MMIO window,
//! a side-effect SPR, a system or cache form, an indirect jump or call, or memory through a pointer the tracker cannot
//! bound; `stock_state` when it uses absolute data addresses, calls, or jumps or branches out of its own body (a tail
//! call or a conditional exit, which hands control to another function exactly as `jal` does); otherwise `pure`.

use std::collections::BTreeSet;

use aeon_target::{MmioWindow, SprEntry};

use crate::item::{Item, Op};
use crate::regs::{Regs, Val};

/// The class, ordered so that the stricter one is larger.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Class {
    /// No stock state, no peripheral.
    Pure,
    /// Reads or writes stock data, or calls stock functions.
    StockState,
    /// May touch peripherals or side-effect state.
    Mmio,
}

impl Class {
    /// The schema name.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::Pure => "pure",
            Self::StockState => "stock_state",
            Self::Mmio => "mmio",
        }
    }

    /// Parse a declared class.
    #[must_use]
    pub fn parse(text: &str) -> Option<Self> {
        [Self::Pure, Self::StockState, Self::Mmio].into_iter().find(|c| c.name() == text)
    }
}

/// Why a function got its class.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Reason {
    /// A stable id: `mmio-window`, `mmio-address-formed`, `unbounded-pointer`, `spr-side-effect`, `spr-unresolved`,
    /// `system-form`, `indirect-call`, `indirect-jump`, `stock-data`, `call`, `tail-jump`.
    pub kind: &'static str,
    /// Instruction address.
    pub addr: u32,
    /// Window id, SPR name, mnemonic or target.
    pub detail: String,
    /// The class this reason forces.
    pub class: Class,
}

/// The result for one function.
#[derive(Clone, Debug)]
pub struct Classified {
    /// The class (the strictest reason).
    pub class: Class,
    /// False when the instruction list holds something that could not be decoded.
    pub complete: bool,
    /// Reasons, in address order, without repeats.
    pub reasons: Vec<Reason>,
    /// Direct call targets, and the targets of jumps or branches that leave the body (tail calls).
    pub calls: Vec<u32>,
}

/// What the classifier needs to know about the target.
pub struct Env<'a> {
    /// MMIO windows of the SoC and the board.
    pub windows: &'a [MmioWindow],
    /// The core's SPR list.
    pub sprs: &'a [SprEntry],
    /// The link register number (`jr` of it is a return).
    pub link: u8,
}

fn is_system(base: &str) -> bool {
    matches!(base, "ei" | "di" | "rfe" | "sys" | "trap" | "wait" | "return" | "dm" | "em")
        || base.starts_with("sync")
        || ["flush", "invalidate", "lock", "prefetch"].iter().any(|k| base.contains(k))
}

impl Env<'_> {
    fn window(&self, addr: u32) -> Option<&MmioWindow> {
        // The narrowest window that holds the address names it best; the register-space window is the fallback.
        self.windows.iter().filter(|w| w.contains(u64::from(addr))).min_by_key(|w| w.scan_end() - w.base)
    }

    /// True when some MMIO window overlaps the addresses `lo..hi` (`hi` exclusive), by the window's own extent
    /// ([`MmioWindow::scan_end`]). Callers that must know whether a value can be a device address ask here, so the
    /// windows have one definition.
    #[must_use]
    pub fn window_overlaps(&self, lo: u64, hi: u64) -> bool {
        self.windows.iter().any(|w| w.base < hi && lo < w.scan_end())
    }

    fn spr_reason(&self, item: &Item, regs: &Regs) -> Option<Reason> {
        let base = item.base();
        let write = base.starts_with("mtspr");
        let number = match item.ops.as_slice() {
            _ if item.symbolic => None,
            [Op::Reg(_), Op::Reg(a), Op::Imm(k)] if base == "mfspr" => Some((regs.get(*a), *k)),
            [Op::Reg(a), Op::Reg(_), Op::Imm(k)] if base == "mtspr" => Some((regs.get(*a), *k)),
            [Op::Reg(_) | Op::Imm(_), Op::Imm(k)] if base.ends_with("spr1") => Some((Val::Const(0), *k)),
            _ => None,
        };
        let at = item.addr;
        let Some((Val::Const(a), k)) = number else {
            return Some(Reason {
                kind: "spr-unresolved",
                addr: at,
                detail: item.mnemonic.clone(),
                class: Class::Mmio,
            });
        };
        let n = a.wrapping_add(k as u32);
        let entry = self.sprs.iter().find(|e| e.number == n);
        let effect = entry.map(|e| if write { e.write } else { e.read });
        if effect.is_some_and(|e| !e.is_side_effect()) {
            return None;
        }
        let name = entry.map_or_else(|| format!("{n:#x} (not listed)"), |e| e.name.clone());
        Some(Reason { kind: "spr-side-effect", addr: at, detail: name, class: Class::Mmio })
    }

    fn mem_reason(&self, item: &Item, regs: &Regs, off: i64, base: u8) -> Option<Reason> {
        let (addr, class) = (item.addr, Class::StockState);
        match regs.get(base) {
            Val::Stack => None,
            Val::Const(c) if !item.symbolic => {
                let a = c.wrapping_add(off as u32);
                Some(match self.window(a) {
                    Some(w) => {
                        Reason { kind: "mmio-window", addr, detail: format!("{} {a:#x}", w.id), class: Class::Mmio }
                    }
                    None => Reason { kind: "stock-data", addr, detail: format!("{a:#x}"), class },
                })
            }
            _ => Some(Reason { kind: "unbounded-pointer", addr, detail: item.mnemonic.clone(), class: Class::Mmio }),
        }
    }

    fn formed(&self, item: &Item, regs: &Regs) -> Option<Reason> {
        let Some(Op::Reg(d)) = item.ops.first() else { return None };
        let Val::Const(c) = regs.get(*d) else { return None };
        let w = self.window(c)?;
        Some(Reason {
            kind: "mmio-address-formed",
            addr: item.addr,
            detail: format!("{} {c:#x}", w.id),
            class: Class::Mmio,
        })
    }

    fn control_reason(&self, item: &Item) -> Option<Reason> {
        let at = item.addr;
        let indirect = |kind| Reason { kind, addr: at, detail: item.mnemonic.clone(), class: Class::Mmio };
        match (item.base(), item.ops.as_slice()) {
            ("jalr", _) => Some(indirect("indirect-call")),
            ("jr", [Op::Reg(r)]) if *r != self.link => Some(indirect("indirect-jump")),
            _ => None,
        }
    }
}

/// Classify the instructions of one function.
#[must_use]
pub fn classify(items: &[Item], env: &Env) -> Classified {
    let starts = items.first().map_or(0, |i| i.addr);
    let end = items.last().map_or(0, |i| i.addr + u32::from(i.len));
    let joins: BTreeSet<u32> = items
        .iter()
        .flat_map(|i| i.ops.iter())
        .filter_map(|o| if let Op::Target(t) = o { Some(*t) } else { None })
        .filter(|t| (starts..end).contains(t))
        .collect();
    let (mut regs, mut reasons, mut calls) = (Regs::default(), Vec::new(), Vec::new());
    let complete = !items.is_empty() && items.iter().all(|i| i.mnemonic != ".word");
    for item in items {
        if joins.contains(&item.addr) {
            regs.forget();
        }
        reasons.extend(item_reasons(item, &regs, env, (starts, end), &mut calls));
        regs.apply(item);
        reasons.extend(env.formed(item, &regs));
        if matches!(item.base(), "jal" | "jalr" | "j") {
            regs.forget();
        }
    }
    reasons.sort_by_key(|r| (r.addr, r.kind));
    reasons.dedup_by(|a, b| a.addr == b.addr && a.kind == b.kind && a.detail == b.detail);
    let class = reasons.iter().map(|r| r.class).max().unwrap_or(Class::Pure);
    Classified { class, complete, reasons, calls }
}

fn item_reasons(item: &Item, regs: &Regs, env: &Env, body: (u32, u32), calls: &mut Vec<u32>) -> Vec<Reason> {
    let mut out = Vec::new();
    let base = item.base();
    if matches!(base, "mfspr" | "mtspr" | "mfspr1" | "mtspr1") {
        out.extend(env.spr_reason(item, regs));
    } else if is_system(base) {
        out.push(Reason { kind: "system-form", addr: item.addr, detail: item.mnemonic.clone(), class: Class::Mmio });
    }
    for op in &item.ops {
        if let Op::Mem { off, base } = op {
            out.extend(env.mem_reason(item, regs, *off, *base));
        }
    }
    out.extend(env.control_reason(item));
    if base == "jal"
        && let Some(Op::Target(t)) = item.ops.first()
    {
        calls.push(*t);
        out.push(Reason { kind: "call", addr: item.addr, detail: format!("{t:#x}"), class: Class::StockState });
    }
    out.extend(tail_jump(item, body, calls));
    out
}

/// A direct jump or branch (any instruction with a target operand except `jal`) whose target is outside `body`
/// (`start..end`, the function table range) transfers control to another function: it is a call for classification, so
/// the callee's class propagates too. A target that is a relocation is unknown, hence outside. A conditional branch is
/// treated the same as an unconditional one, because the exit path is reachable either way. An indirect `jr` is not
/// handled here: `control_reason` already classes it `mmio`.
fn tail_jump(item: &Item, (start, end): (u32, u32), calls: &mut Vec<u32>) -> Option<Reason> {
    if item.base() == "jal" {
        return None;
    }
    let target = item.ops.iter().find_map(|o| if let Op::Target(t) = o { Some(*t) } else { None })?;
    if !item.symbolic && (start..end).contains(&target) {
        return None;
    }
    if !item.symbolic {
        calls.push(target);
    }
    Some(Reason { kind: "tail-jump", addr: item.addr, detail: format!("{target:#x}"), class: Class::StockState })
}
