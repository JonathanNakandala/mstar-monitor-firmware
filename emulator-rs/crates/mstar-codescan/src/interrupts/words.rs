//! What speaks for and against a counted word being the clock.

use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write;

use super::{App, linear};
use crate::RefKind;

/// Who else touches a word.
#[derive(Debug, Default)]
pub(crate) struct Users {
    /// Other functions that read it.
    pub(crate) readers: usize,
    /// Other functions that store something in it that is not known to be zero.
    pub(crate) writers: usize,
}

/// The users of `word` other than the function at offset `own`.
pub(crate) fn users(app: &App, word: u32, own: usize) -> Users {
    let (mut readers, mut writers) = (BTreeSet::new(), BTreeSet::new());
    for r in app.scan.refs.iter().filter(|r| r.value == word) {
        let Some(owner) = app.owner(r.at).filter(|o| *o != own) else { continue };
        match r.kind {
            RefKind::Read => _ = readers.insert(owner),
            RefKind::Write => _ = writers.insert(owner),
            RefKind::Built => {}
        }
    }
    let clears = |at: &usize| {
        let stores = linear::read(app, *at, Some(usize::MAX)).stores;
        let mut here = stores.iter().filter(|s| s.address == Some(word)).peekable();
        here.peek().is_some() && here.all(|s| s.value == Some(0))
    };
    Users { readers: readers.len(), writers: writers.iter().filter(|w| !clears(w)).count() }
}

/// The clock word among those the function at offset `at` counts in: the one, and why it is or is not certain.
pub(crate) fn clock(app: &App, at: usize) -> Option<(u32, bool, String)> {
    let counted = linear::read(app, at, None).counted;
    let found: BTreeMap<u32, Users> = counted.iter().map(|w| (*w, users(app, *w, at))).collect();
    let read: Vec<(&u32, &Users)> = found.iter().filter(|(_, u)| u.readers > 0).collect();
    let (word, u) = read.iter().max_by_key(|(w, u)| (u.readers, u32::MAX - **w)).copied()?;
    let certain = read.len() == 1 && u.writers == 0;
    let mut words = format!("{word:#x} is raised by one on every call, and read by {} other function(s)", u.readers);
    if u.writers > 0 {
        let _ = write!(words, "; {} other function(s) also change it, so it may not be the clock", u.writers);
    }
    if read.len() > 1 {
        let _ = write!(words, "; {} words are counted and read elsewhere, the most read one is named", read.len());
    }
    Some((*word, certain, words))
}
