//! A small evaluator for the `QF_BV` subset the printer (and the files) use: `declare-const` takes its value from the
//! caller, `define-fun` with no arguments is evaluated in order. Values are at most 64 bits; Bool is width 0.

use std::collections::HashMap;

#[derive(Debug, Clone)]
enum S {
    Atom(String),
    List(Vec<S>),
}

/// A bit-vector value (`w` bits, 0 for Bool) as the evaluator returns it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Val {
    /// Width in bits; 0 for a Bool.
    pub w: u32,
    /// The value, below `2^w` (0 or 1 for a Bool).
    pub v: u64,
}

fn parse(text: &str) -> Result<Vec<S>, String> {
    let cleaned: String = text.lines().map(|l| l.split(';').next().unwrap_or("")).collect::<Vec<_>>().join(" ");
    let spaced = cleaned.replace('(', " ( ").replace(')', " ) ");
    let mut stack: Vec<Vec<S>> = vec![vec![]];
    for tok in spaced.split_whitespace() {
        match tok {
            "(" => stack.push(vec![]),
            ")" => {
                let done = stack.pop().ok_or("unbalanced )")?;
                stack.last_mut().ok_or("unbalanced )")?.push(S::List(done));
            }
            t => stack.last_mut().ok_or("empty stack")?.push(S::Atom(t.to_string())),
        }
    }
    if stack.len() != 1 {
        return Err("unbalanced (".into());
    }
    stack.pop().ok_or_else(|| "empty".into())
}

fn mask(w: u32) -> u64 {
    if w >= 64 { u64::MAX } else { (1u64 << w) - 1 }
}

fn signed(x: Val) -> i64 {
    let s = 64 - x.w;
    ((x.v << s) as i64) >> s
}

fn bv(w: u32, v: u64) -> Val {
    Val { w, v: v & mask(w) }
}

fn atom(a: &str, env: &HashMap<String, Val>) -> Result<Val, String> {
    if let Some(h) = a.strip_prefix("#x") {
        return Ok(bv(4 * h.len() as u32, u64::from_str_radix(h, 16).map_err(|e| e.to_string())?));
    }
    if let Some(b) = a.strip_prefix("#b") {
        return Ok(bv(b.len() as u32, u64::from_str_radix(b, 2).map_err(|e| e.to_string())?));
    }
    match a {
        "true" => Ok(Val { w: 0, v: 1 }),
        "false" => Ok(Val { w: 0, v: 0 }),
        _ => env.get(a).copied().ok_or_else(|| format!("unknown symbol {a}")),
    }
}

fn number(s: &S) -> Result<u32, String> {
    match s {
        S::Atom(a) => a.parse().map_err(|_| format!("bad number {a}")),
        S::List(_) => Err("number expected".into()),
    }
}

fn indexed(head: &[S], x: Val) -> Result<Val, String> {
    let name = match head.get(1) {
        Some(S::Atom(n)) => n.as_str(),
        _ => return Err("bad indexed operator".into()),
    };
    let n = |i: usize| head.get(i).ok_or_else(|| "missing index".to_string()).and_then(number);
    match name {
        "extract" => Ok(bv(n(2)? - n(3)? + 1, x.v >> n(3)?)),
        "zero_extend" => Ok(bv(x.w + n(2)?, x.v)),
        "sign_extend" => Ok(bv(x.w + n(2)?, signed(x) as u64)),
        other => Err(format!("unsupported operator {other}")),
    }
}

#[allow(clippy::many_single_char_names)] // operands x, y and width w of one operator
fn apply(op: &str, a: &[Val]) -> Result<Val, String> {
    let (x, y) = (a.first().copied(), a.get(1).copied());
    let (Some(x), y) = (x, y) else { return Err(format!("{op} without arguments")) };
    let w = x.w;
    let b = |v: bool| Val { w: 0, v: u64::from(v) };
    let Some(y) = y else {
        return match op {
            "bvnot" => Ok(bv(w, !x.v)),
            "bvneg" => Ok(bv(w, x.v.wrapping_neg())),
            "not" => Ok(b(x.v == 0)),
            _ => Err(format!("unsupported unary {op}")),
        };
    };
    let amount = if y.v >= u64::from(w) { None } else { Some(y.v as u32) };
    Ok(match op {
        "bvadd" => bv(w, x.v.wrapping_add(y.v)),
        "bvsub" => bv(w, x.v.wrapping_sub(y.v)),
        "bvmul" => bv(w, x.v.wrapping_mul(y.v)),
        "bvudiv" => bv(w, x.v.checked_div(y.v).unwrap_or(u64::MAX)),
        "bvsdiv" if y.v == 0 => bv(w, if signed(x) < 0 { 1 } else { u64::MAX }),
        "bvsdiv" => bv(w, signed(x).wrapping_div(signed(y)) as u64),
        "bvand" | "and" => bv(w, x.v & y.v),
        "bvor" | "or" => bv(w, x.v | y.v),
        "bvxor" => bv(w, x.v ^ y.v),
        "bvshl" => bv(w, amount.map_or(0, |s| x.v << s)),
        "bvlshr" => bv(w, amount.map_or(0, |s| x.v >> s)),
        "bvashr" => bv(w, (signed(x) >> amount.unwrap_or(w - 1)) as u64),
        "bvult" => b(x.v < y.v),
        "bvule" => b(x.v <= y.v),
        "bvugt" => b(x.v > y.v),
        "bvuge" => b(x.v >= y.v),
        "bvslt" => b(signed(x) < signed(y)),
        "bvsle" => b(signed(x) <= signed(y)),
        "bvsgt" => b(signed(x) > signed(y)),
        "bvsge" => b(signed(x) >= signed(y)),
        "=" => b(x.v == y.v),
        "distinct" => b(x.v != y.v),
        "concat" => Val { w: x.w + y.w, v: x.v << y.w | y.v },
        _ => return Err(format!("unsupported operator {op}")),
    })
}

fn eval(s: &S, env: &HashMap<String, Val>) -> Result<Val, String> {
    match s {
        S::Atom(a) => atom(a, env),
        S::List(items) => match items.first() {
            Some(S::Atom(op)) if op == "ite" => {
                let c = eval(items.get(1).ok_or("ite")?, env)?;
                eval(items.get(if c.v != 0 { 2 } else { 3 }).ok_or("ite")?, env)
            }
            Some(S::List(head)) => indexed(head, eval(items.get(1).ok_or("missing argument")?, env)?),
            Some(S::Atom(op)) => {
                let args = items.iter().skip(1).map(|i| eval(i, env)).collect::<Result<Vec<_>, _>>()?;
                apply(op, &args)
            }
            None => Err("empty application".into()),
        },
    }
}

/// A parsed script, evaluated many times with different inputs.
pub struct Script(Vec<S>);

impl Script {
    /// Parses the text.
    ///
    /// # Errors
    /// Unbalanced parentheses.
    pub fn parse(text: &str) -> Result<Self, String> {
        parse(text).map(Self)
    }

    /// Evaluates the script: every `declare-const` reads its value from `inputs` (a missing input is an error), every
    /// `define-fun` without arguments is evaluated in order. Returns the value of every declared and defined name.
    ///
    /// # Errors
    /// An unsupported operator or a missing input.
    pub fn run(&self, inputs: &HashMap<String, u64>) -> Result<HashMap<String, Val>, String> {
        let mut env: HashMap<String, Val> = HashMap::new();
        for cmd in &self.0 {
            let S::List(c) = cmd else { continue };
            let (Some(S::Atom(head)), Some(S::Atom(name))) = (c.first(), c.get(1)) else { continue };
            match head.as_str() {
                "declare-const" => {
                    let w = match c.get(2) {
                        Some(S::List(l)) => number(l.get(2).ok_or("sort")?)?,
                        _ => 0,
                    };
                    let v = *inputs.get(name).ok_or_else(|| format!("no value for input {name}"))?;
                    env.insert(name.clone(), bv(w, v));
                }
                "define-fun" => {
                    let v = eval(c.get(4).ok_or("define-fun body")?, &env)?;
                    env.insert(name.clone(), v);
                }
                _ => {}
            }
        }
        Ok(env)
    }
}
