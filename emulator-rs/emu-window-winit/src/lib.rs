//! Window backend for `emu-window`: a winit 0.30 event loop on the main thread and a softbuffer presenter.
//! The machine uses `Rc` and is not `Send`, so the `App` is built on the main thread and ticked inside the event loop,
//! one `App::tick` per redraw (`ticks_per_frame` virtual ticks; the pacing is the emulator's speed, capped at about 60 Hz).
//! Scaling: `emu_window::scale` places the frame in the window (zoom in logical points times the display scale factor,
//! or fit with the aspect kept; nearest neighbour or smooth); the picture and the mouse use the same placement. This crate has no `unsafe`; the libraries have their own.
#![forbid(unsafe_code)]

mod backend;
mod native_menu;
mod shot;
pub mod translate;

pub use backend::{Loader, Options, run, run_with};
