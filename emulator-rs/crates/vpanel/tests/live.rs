//! The live window's picture thread and smoke-run bound (`vpanel::live`). No window and no dump.
#![allow(clippy::unwrap_used)]

use std::sync::Arc;
use std::sync::mpsc;
use std::time::Duration;

use vpanel::live::{Ahead, Ask, Progress, Stage, time_limit, watchdog};

#[test]
fn pictures_arrive_in_order_one_ahead() {
    let (log, seen) = mpsc::channel();
    let (info, mut ahead) = Ahead::start(move || {
        let mut n = 0_u32;
        Ok(("ready", move |a: Ask| {
            log.send(a).unwrap();
            (a == Ask::Next).then(|| {
                n += 1;
                Ok((n <= 4).then_some(n))
            })
        }))
    })
    .unwrap();
    assert_eq!(info, "ready");
    assert_eq!(ahead.next(true), Ok(Some(1)));
    ahead.tell(Ask::Square(40, 0));
    assert_eq!(ahead.next(true), Ok(Some(2)));
    // Paused: the picture already asked for is delivered and no further one is asked for.
    assert_eq!(ahead.next(false), Ok(Some(3)));
    assert_eq!(ahead.next(false), Ok(Some(4)));
    assert_eq!(ahead.next(false), Ok(None));
    drop(ahead);
    let asks: Vec<Ask> = seen.iter().collect();
    assert_eq!(asks.iter().filter(|&&a| a == Ask::Next).count(), 5);
    assert_eq!(asks.iter().filter(|&&a| a != Ask::Next).count(), 1);
}

#[test]
fn a_set_up_that_fails_is_reported() {
    let r = Ahead::<u32>::start(|| Err::<((), fn(Ask) -> Option<Result<Option<u32>, String>>), _>("no dump".into()));
    assert_eq!(r.err(), Some("no dump".to_string()));
}

/// The case that hung: redraws stop (or never come), so no count can end the run.
#[test]
fn a_run_without_redraws_is_ended_with_its_state() {
    let progress = Arc::new(Progress::default());
    progress.stage(Stage::Running);
    progress.redrawn(12, 7, true);
    let (tx, rx) = mpsc::channel();
    let _alive = watchdog(Duration::from_millis(20), progress, move |s| tx.send(s).unwrap());
    let state = rx.recv_timeout(Duration::from_secs(30)).unwrap();
    assert_eq!(state, "window running, redraws 12, updates 7, paused true");
}

#[test]
fn a_finished_run_stands_the_watchdog_down() {
    let (tx, rx) = mpsc::channel::<String>();
    drop(watchdog(Duration::from_secs(3600), Arc::default(), move |s| tx.send(s).unwrap()));
    // The thread ends without calling: its sender is dropped with the closure.
    assert_eq!(rx.recv_timeout(Duration::from_secs(30)), Err(mpsc::RecvTimeoutError::Disconnected));
}

#[test]
fn a_smoke_run_always_has_a_limit() {
    assert_eq!(time_limit(None, None), None);
    assert_eq!(time_limit(None, Some(600)), Some(Duration::from_secs(120)));
    assert_eq!(time_limit(Some(5), Some(600)), Some(Duration::from_secs(5)));
}
