//! Booting, and the census of calls over the key walk.
use crate::input::err;
use anyhow::{Result, anyhow};
use emu_keys::{Driver, Probe, parse};
use emu_machine::{APP_ENTRY, BOOT_LIMIT, Board, Machine, embedded};
use emu_osd::OsdMap;
use serde_json::{Map, Value, json};
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;

pub(crate) fn boot(image: &str, board: Option<String>) -> Result<(Machine, Board)> {
    let flash = emu_core::dump::read(image)?;
    let board = match board {
        Some(p) => Board::load_file(std::path::Path::new(&p)).map_err(err)?,
        None => embedded("dell-up2718q").map_err(err)?,
    };
    let mut m = Machine::from_board(&flash, board.clone()).map_err(err)?;
    m.run_until(&[APP_ENTRY], BOOT_LIMIT).map_err(err)?;
    Ok((m, board))
}

pub(crate) fn census(a: &[String], board: Option<String>) -> Result<()> {
    let (mut m, board) = boot(&a[2], board)?;
    let map = OsdMap::for_board(&board.id).ok_or_else(|| anyhow!("no OSD map"))?;
    let list: Vec<u32> = serde_json::from_slice(&emu_core::dump::read(&a[4])?)?;
    type Seen = Rc<RefCell<BTreeMap<u32, (u64, BTreeSet<[u32; 6]>)>>>;
    let seen: Seen = Rc::default();
    for addr in &list {
        let (addr, s) = (*addr, Rc::clone(&seen));
        m.add_call_hook(addr, move |r, _| {
            let mut s = s.borrow_mut();
            let e = s.entry(addr).or_default();
            e.0 += 1;
            if e.1.len() < 48 {
                e.1.insert([r[3], r[4], r[5], r[6], r[7], r[8]]);
            }
            Ok(0)
        });
    }
    let at = m.main_loop().map_err(err)?;
    m.run_until(&[at], BOOT_LIMIT).map_err(err)?;
    let probe = Probe {
        ui_state: map.ui_state,
        page_var: map.page_var,
        focus_word: map.focus_word,
        names: std::iter::empty().collect(),
    };
    let mut driver = Driver::start(&mut m, probe, 250).map_err(err)?;
    for cmd in &parse(&std::fs::read_to_string(&a[3])?).map_err(err)? {
        driver.exec(&mut m, cmd, &mut |_| {}).map_err(err)?;
    }
    driver.close(&mut m);
    let mut out = Map::new();
    for (k, (n, set)) in seen.borrow().iter() {
        out.insert(k.to_string(), json!({"calls": n, "args": set.iter().collect::<Vec<_>>()}));
    }
    println!("{}", Value::Object(out));
    Ok(())
}
