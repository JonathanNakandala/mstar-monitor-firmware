//! What the live window needs beside drawing: the pictures made one ahead on their own thread, and a bound on a smoke
//! run. The redraw count ends a healthy run; a run whose redraws stop (no event
//! from the window system, a stuck firmware call, a stuck source) never reaches it, so a second thread watches the
//! clock and reports where the run stood.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8, AtomicU64, Ordering};
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender};
use std::thread::JoinHandle;
use std::time::Duration;

/// What the window asks of the thread that makes the pictures.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Ask {
    /// The next picture.
    Next,
    /// Change the moving square: size and speed steps.
    Square(i64, i64),
}

type Made<T> = Result<Option<T>, String>;

/// Pictures made on their own thread, one ahead of the one being drawn, so that an update costs the longer of making
/// and drawing instead of their sum. Every picture made is delivered, in order. The maker is built on its thread (the
/// emulated machine cannot move between threads).
pub struct Ahead<T> {
    ask: Option<Sender<Ask>>,
    made: Receiver<Made<T>>,
    pending: bool,
    thread: Option<JoinHandle<()>>,
}

impl<T: Send + 'static> Ahead<T> {
    /// Runs `set_up` on a new thread and waits for it; it returns something for the caller and the maker. The maker
    /// answers [`Ask::Next`] with `Some` (the inner `None` is the end of the source) and other asks with `None`.
    ///
    /// # Errors
    /// The error of `set_up`, or no thread.
    pub fn start<I, M>(set_up: impl FnOnce() -> Result<(I, M), String> + Send + 'static) -> Result<(I, Self), String>
    where
        I: Send + 'static,
        M: FnMut(Ask) -> Option<Made<T>>,
    {
        let (ask, asked) = mpsc::channel();
        let (give, made) = mpsc::channel();
        let (ready, started) = mpsc::channel();
        let thread = std::thread::Builder::new()
            .name("pictures".into())
            .spawn(move || match set_up() {
                Ok((info, mut maker)) => {
                    if ready.send(Ok(info)).is_ok() {
                        for a in asked {
                            if let Some(out) = maker(a)
                                && give.send(out).is_err()
                            {
                                break;
                            }
                        }
                    }
                }
                Err(e) => drop(ready.send(Err(e))),
            })
            .map_err(|e| e.to_string())?;
        let info = started.recv().map_err(|_| "the picture thread stopped".to_string())??;
        Ok((info, Self { ask: Some(ask), made, pending: false, thread: Some(thread) }))
    }

    /// Sends an ask that has no picture as its answer; it takes effect from the first picture not yet asked for.
    pub fn tell(&self, a: Ask) {
        if let Some(s) = &self.ask {
            let _ = s.send(a);
        }
    }

    /// The next picture (`None` at the end of the source). With `more`, the one after it is asked for at once.
    ///
    /// # Errors
    /// The maker's error, or its thread is gone.
    pub fn next(&mut self, more: bool) -> Made<T> {
        if !self.pending {
            self.tell(Ask::Next);
        }
        let out = self.made.recv().map_err(|_| "the picture thread stopped".to_string())?;
        self.pending = more;
        if more {
            self.tell(Ask::Next);
        }
        out
    }
}

impl<T> Drop for Ahead<T> {
    /// Ends the thread and waits for it, so that the source is closed before the program ends.
    fn drop(&mut self) {
        self.ask = None;
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
}

/// Where the run is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Stage {
    /// Booting the firmware and settling on the first picture.
    Booting,
    /// Making the window.
    Opening,
    /// The window is up.
    Running,
}

/// What the window has done so far, readable from the watching thread.
#[derive(Debug, Default)]
pub struct Progress {
    stage: AtomicU8,
    redraws: AtomicU64,
    updates: AtomicU64,
    paused: AtomicBool,
}

impl Progress {
    /// Moves to `stage`.
    pub fn stage(&self, stage: Stage) {
        self.stage.store(stage as u8, Ordering::Relaxed);
    }

    /// Records the counts after a redraw.
    pub fn redrawn(&self, redraws: u64, updates: u64, paused: bool) {
        self.redraws.store(redraws, Ordering::Relaxed);
        self.updates.store(updates, Ordering::Relaxed);
        self.paused.store(paused, Ordering::Relaxed);
    }

    /// One line saying where the run stood.
    #[must_use]
    pub fn describe(&self) -> String {
        let stage = match self.stage.load(Ordering::Relaxed) {
            0 => "booting",
            1 => "opening the window",
            _ => "window running",
        };
        format!(
            "{stage}, redraws {}, updates {}, paused {}",
            self.redraws.load(Ordering::Relaxed),
            self.updates.load(Ordering::Relaxed),
            self.paused.load(Ordering::Relaxed)
        )
    }
}

/// The wall-clock limit of a run: the one asked for, else one for a smoke run of `redraws` (ten redraws a second is a
/// third of the slowest rate measured), else none.
#[must_use]
pub fn time_limit(seconds: Option<u64>, redraws: Option<u64>) -> Option<Duration> {
    seconds.or_else(|| redraws.map(|n| 60 + n / 10)).map(Duration::from_secs)
}

/// Calls `expired` with [`Progress::describe`] after `limit`, unless the returned sender is dropped first.
pub fn watchdog(limit: Duration, progress: Arc<Progress>, expired: impl FnOnce(String) + Send + 'static) -> Sender<()> {
    let (stand_down, watched) = mpsc::channel();
    std::thread::spawn(move || {
        if watched.recv_timeout(limit) == Err(RecvTimeoutError::Timeout) {
            expired(progress.describe());
        }
    });
    stand_down
}
