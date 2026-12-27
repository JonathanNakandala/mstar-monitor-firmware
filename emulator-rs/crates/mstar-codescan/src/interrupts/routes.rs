//! From the exception entries, or without them from the shape of a dispatcher, to candidates.

use std::collections::BTreeSet;

use super::linear::{self, Facts};
use super::vectors::{Handed, follow};
use super::{App, Candidate, Interrupts, PIC_STATUS, Role, SOURCE_VECTOR, StartUp, TIMER_MODE, TIMER_VECTOR, words};
use crate::RefKind;

/// Most candidates of the fallback searches.
const MOST: usize = 5;

pub(crate) fn search(app: &App, start_up: StartUp) -> Interrupts {
    let mut out = Interrupts::default();
    let routine = |n: usize| match follow(start_up, n)? {
        Handed::To(a) => app.offset(a),
        Handed::Through(slot) => installed(app, slot),
    };
    let (timer, source) = (routine(TIMER_VECTOR), routine(SOURCE_VECTOR));
    if let Some(at) = timer.or(source) {
        let mut why = vec![match (timer, source) {
            (Some(t), Some(s)) if t == s => {
                format!(
                    "the timer exception ({TIMER_VECTOR}) and the hardware one ({SOURCE_VECTOR}) both hand over to it"
                )
            }
            (Some(_), _) => format!("the timer exception ({TIMER_VECTOR}) hands over to it"),
            _ => format!("the hardware exception ({SOURCE_VECTOR}) hands over to it; no entry for the timer was read"),
        }];
        entry(app, at, timer.is_some(), &mut why, &mut out);
        return out;
    }
    out.notes.push("no exception entry in the start-up code leads into the application".to_owned());
    by_shape(app, &mut out);
    out
}

/// The routine that code stores in the word `slot`: the only one, or none.
fn installed(app: &App, slot: u32) -> Option<usize> {
    let mut found = BTreeSet::new();
    for r in app.scan.refs.iter().filter(|r| r.value == slot && r.kind == RefKind::Write) {
        let facts = linear::read(app, app.owner(r.at)?, Some(usize::MAX));
        found.extend(facts.stores.iter().filter(|s| s.address == Some(slot)).filter_map(|s| app.offset(s.value?)));
    }
    if found.len() == 1 { found.first().copied() } else { None }
}

/// The functions in entry 0 that count in a word: address, word, whether the word is certain, and the reason.
type Counting = Vec<(u32, u32, bool, String)>;

/// The candidates for the entry routine at offset `at`.
fn entry(app: &App, at: usize, is_timer: bool, why: &mut Vec<String>, out: &mut Interrupts) {
    let facts = linear::read(app, at, None);
    let dispatches = facts.spr_read.contains(&PIC_STATUS);
    notes_of(&facts, why);
    let table = facts.calls_table.filter(|_| dispatches);
    let timers = table.map_or_else(Vec::new, |t| registered(app, t));
    if let Some(t) = table {
        why.push(format!("it calls the entry of the table at {t:#x} for the source; entry 0 is the timer's"));
    }
    let entry_address = app.address(at);
    let functions: Counting = timers
        .iter()
        .filter_map(|&f| words::clock(app, app.offset(f)?).map(|(word, certain, words)| (f, word, certain, words)))
        .collect();
    // Sure that it serves the timer: the timer's exception leads here, or it sets the timer up again itself.
    let is_timer = is_timer || facts.spr_written.contains(&TIMER_MODE);
    let mut likely =
        is_timer && dispatches && timers.len() == 1 && functions.len() == 1 && functions.iter().all(|f| f.2);
    let mut word = (functions.len() == 1).then(|| functions.first().map(|f| f.1)).flatten();
    if let Some((f, _, _, words)) = functions.first() {
        why.push(format!("entry 0 is set to the function at {f:#x}"));
        why.push(words.clone());
    } else if !timers.is_empty() {
        why.push("entry 0 is set, but the function there does not count in a word".to_owned());
    } else if let Some((own, certain, words)) = words::clock(app, at) {
        // No table: the routine counts itself.
        why.push(words);
        (word, likely) = (Some(own), is_timer && certain);
    } else {
        why.push("the function that counts the time was not found".to_owned());
    }
    if timers.len() > 1 {
        out.notes.push(format!(
            "{} functions are put in entry 0; which one runs is not settled, so two tick words can be equally good",
            timers.len()
        ));
    }
    out.candidates.push(Candidate {
        address: entry_address,
        role: Role::Entry,
        likely,
        tick_word: word,
        evidence: why.clone(),
    });
    out.candidates.extend(functions.into_iter().map(|(f, word, _, words)| Candidate {
        address: f,
        role: Role::TimerFunction,
        likely,
        tick_word: Some(word),
        evidence: vec![
            format!("the dispatcher at {entry_address:#x} has it as entry 0 of its table"),
            words,
            "it serves the timer only: other interrupts need the dispatcher".to_owned(),
        ],
    }));
}

/// What the entry routine does with the interrupt and timer registers.
fn notes_of(facts: &Facts, why: &mut Vec<String>) {
    if facts.spr_read.contains(&PIC_STATUS) {
        why.push(format!("it reads which interrupt source is pending (SPR {PIC_STATUS:#x})"));
    }
    if facts.spr_written.contains(&PIC_STATUS) {
        why.push("it acknowledges the source there".to_owned());
    }
    if facts.spr_written.contains(&TIMER_MODE) {
        why.push(format!("it sets up the timer again (SPR {TIMER_MODE:#x})"));
    }
}

/// The functions that code puts in entry 0 of the table at `table`: by a store, or through a function that stores its
/// second argument in the entry its first one names.
fn registered(app: &App, table: u32) -> Vec<u32> {
    let mut found = BTreeSet::new();
    let mut setters = BTreeSet::new();
    let touching: BTreeSet<usize> =
        app.scan.refs.iter().filter(|r| r.value == table).filter_map(|r| app.owner(r.at)).collect();
    for at in touching {
        let facts = linear::read(app, at, Some(usize::MAX));
        found.extend(facts.stores.iter().filter(|s| s.address == Some(table)).filter_map(|s| s.value));
        if linear::read(app, at, None).stores.iter().any(|s| s.table == Some(table) && s.second_argument) {
            setters.insert(at);
        }
    }
    let mut all = setters.clone();
    let mut new = setters;
    // A setter may be reached through functions that hand their arguments on.
    for _ in 0..3 {
        let mut next = BTreeSet::new();
        for call in app.scan.calls.iter().filter(|c| new.contains(&c.to)) {
            let Some(owner) = app.owner(call.from) else { continue };
            let facts: Facts = linear::read(app, owner, Some(call.from));
            let Some(site) = facts.calls.iter().find(|s| s.at == call.from && s.to == call.to) else { continue };
            if site.passed_on {
                if all.insert(owner) {
                    next.insert(owner);
                }
            } else if site.r3 == Some(0) {
                found.extend(site.r4);
            }
        }
        new = next;
    }
    found.into_iter().filter(|f| app.offset(*f).is_some()).collect()
}

/// Without a readable entry: a function that reads the pending source and calls through a table. Never "likely".
fn by_shape(app: &App, out: &mut Interrupts) {
    let shaped = app.scan.starts.iter().filter(|s| {
        let facts = linear::read(app, s.at, None);
        facts.spr_read.contains(&PIC_STATUS) && facts.calls_table.is_some()
    });
    let shaped: Vec<usize> = shaped.map(|s| s.at).take(MOST).collect();
    for at in &shaped {
        let mut why = vec!["no exception entry was read; found by what it does".to_owned()];
        entry(app, *at, false, &mut why, out);
    }
    if shaped.len() > 1 {
        out.notes.push(format!("{} functions look like a dispatcher; which one is used is not settled", shaped.len()));
        out.candidates.iter_mut().for_each(|c| c.likely = false);
    }
    out.candidates.sort_by_key(|c| (!c.likely, c.tick_word.is_none()));
}
