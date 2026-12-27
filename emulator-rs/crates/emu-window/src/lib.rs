//! The live OSD window, minus the window. Everything a viewer needs that does not touch a windowing library:
//! composing the emulator's OSD canvas into a pixel frame ([`frame`]), a button panel with a tiny built-in font
//! ([`panel`], [`glyph`]), the keyboard and mouse mapping to the monitor's buttons ([`input`]), a headless input script
//! ([`script`]), and the event loop logic ([`app`]) over two traits: [`sim::Sim`] (the emulator side) and
//! [`present::Presenter`] (the window side). A real backend implements `Presenter` and forwards its events as
//! [`input::Input`]; tests use [`present::Recorder`] and a fake `Sim`. Board-neutral: the buttons come from the board's own
//! `key_press_*` events.
#![forbid(unsafe_code)]
#![allow(clippy::many_single_char_names, clippy::indexing_slicing)]

pub mod app;
mod app_cmd;
mod app_ddc;
mod app_hold;
mod app_keys;
mod app_models;
mod app_more;
mod app_source;
mod app_view;
pub mod cell_painter;
mod checkpoint;
pub mod command;
pub mod family;
pub mod frame;
pub mod glyph;
pub mod help;
mod hold;
pub mod input;
pub mod library;
mod library_match;
pub mod menu;
pub mod menu_draw;
pub mod menu_models;
pub mod models;
pub mod painter;
pub mod panel;
pub mod present;
pub mod report;
pub mod scale;
pub mod script;
pub mod session;
pub mod side;
pub mod sim;
mod sim_ddc;
mod sim_models;
mod sim_more;
pub mod source_attach;
mod source_lower;
pub mod source_menu;
pub mod source_panel;
mod source_signal;
pub mod state;
pub mod status;
