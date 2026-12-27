//! Parsers of the fixtures (test support): the Samsung timed menu walk and the LG poke-assisted page table.
#![allow(dead_code)]

/// Mode word, menu flag, menu cursor and focus half word (65535 = no focus).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct State {
    pub mode: usize,
    pub flag: u32,
    pub cursor: u32,
    pub focus: u16,
}

/// One tap of the timed walk: tick, ADC key code, hold in ticks and the state sampled before the next tap.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct Tap {
    pub tick: u32,
    pub code: String,
    pub hold: u32,
    pub after: State,
}

/// The Samsung walk: variable addresses, last sample tick, state before the first tap and the taps.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct MenuWalk {
    pub build: String,
    /// mode, focus, flag, cursor addresses.
    pub addrs: [u32; 4],
    pub end: u32,
    pub start: State,
    pub taps: Vec<Tap>,
}

fn num(k: &[&str], i: usize, line: &str) -> Result<u32, String> {
    k.get(i).and_then(|w| w.parse().ok()).ok_or_else(|| format!("line {line:?}: number {i}"))
}

fn state(k: &[&str], at: usize, line: &str) -> Result<State, String> {
    Ok(State {
        mode: num(k, at, line)? as usize,
        flag: num(k, at + 1, line)?,
        cursor: num(k, at + 2, line)?,
        focus: u16::try_from(num(k, at + 3, line)?).map_err(|e| e.to_string())?,
    })
}

fn hex(k: &[&str], i: usize, line: &str) -> Result<u32, String> {
    k.get(i).and_then(|w| u32::from_str_radix(w, 16).ok()).ok_or_else(|| format!("line {line:?}: hex {i}"))
}

/// Parses a menu walk (`build`, `addr mode M focus F flag G cursor C` in hex, `source_present T`, `end T`,
/// `start MODE FLAG CURSOR FOCUS`, `tap TICK CODE HOLD MODE FLAG CURSOR FOCUS`).
pub(crate) fn parse_menu_walk(text: &str) -> Result<MenuWalk, String> {
    let start = State { mode: 0, flag: 0, cursor: 0, focus: 0xffff };
    let mut w = MenuWalk { build: String::new(), addrs: [0; 4], end: 0, start, taps: vec![] };
    for raw in text.lines().map(str::trim).filter(|l| !l.is_empty() && !l.starts_with('#')) {
        let k: Vec<&str> = raw.split_whitespace().collect();
        match k.first().copied().unwrap_or_default() {
            "build" => (*k.get(1).ok_or("build")?).clone_into(&mut w.build),
            "addr" => w.addrs = [hex(&k, 2, raw)?, hex(&k, 4, raw)?, hex(&k, 6, raw)?, hex(&k, 8, raw)?],
            "source_present" => {}
            "end" => w.end = num(&k, 1, raw)?,
            "start" => w.start = state(&k, 1, raw)?,
            "tap" => w.taps.push(Tap {
                tick: num(&k, 1, raw)?,
                code: (*k.get(2).ok_or_else(|| format!("line {raw:?}: code"))?).to_owned(),
                hold: num(&k, 3, raw)?,
                after: state(&k, 4, raw)?,
            }),
            _ => return Err(format!("line {raw:?}: unknown")),
        }
    }
    Ok(w)
}

/// One LG page of the poke-assisted page table.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct LgPage {
    pub page: usize,
    pub limit: u32,
    pub state: u32,
    pub open: u16,
    pub accepted: Vec<u16>,
}

/// Parses the LG page table (`page N limit L state S open F accepted ID,ID,...`).
pub(crate) fn parse_pages(text: &str) -> Result<Vec<LgPage>, String> {
    let mut out = vec![];
    for raw in text.lines().map(str::trim).filter(|l| !l.is_empty() && !l.starts_with('#')) {
        let k: Vec<&str> = raw.split_whitespace().collect();
        match k.first().copied().unwrap_or_default() {
            "mode" => {}
            "page" => out.push(LgPage {
                page: num(&k, 1, raw)? as usize,
                limit: num(&k, 3, raw)?,
                state: num(&k, 5, raw)?,
                open: u16::try_from(num(&k, 7, raw)?).map_err(|e| e.to_string())?,
                accepted: k.get(9).map(|l| l.split(',').filter_map(|x| x.parse().ok()).collect()).unwrap_or_default(),
            }),
            _ => return Err(format!("line {raw:?}: unknown")),
        }
    }
    Ok(out)
}
