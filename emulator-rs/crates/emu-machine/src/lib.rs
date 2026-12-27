//! Machine assembly: the AEON core on the Python memory map with the register file, the stock boot's hooks, tick events,
//! snapshot and restore, and the comparable state. The one crate that knows the Python `Machine` (phases, delay skips,
//! tick delivery); everything else is reached through the other crates' APIs.
//!
//! Files: `boot` (building a machine), `hooks` (the stock-routine stand-ins), `tick` (interrupt delivery), `run` (the
//! loop), `dell_pm` (the Dell's 8051 standby processor), `session` (long runs), `scenario` (HDMI/input scenarios), `snapshot`, `fields` (state fields and digests), `dma` (the BDMA engine), `machine` (struct and accessors).
//! Evidence tags in docs: [C] confirmed, [I] inferred, [U] unknown.

mod bare;
mod board;
mod boot;
pub mod cache;
mod call_report;
mod consts;
pub mod dcache;
mod ddc_host;
mod ddc_map;
mod dell_pm;
mod dma;
mod edid_sram;
mod eeprom_part;
mod effects;
mod engine_view;
pub mod events;
mod exception_frame;
mod fields;
mod flash_scratch;
pub mod flash_ways;
mod hdmi_edid;
mod hookctx;
mod hooks;
mod irq;
mod jitter;
mod learn;
mod learned;
mod machine;
mod observe;
mod pm_link;
mod ports;
mod recorder;
mod regtable;
pub mod reservation;
mod run;
mod scenario;
mod session;
mod settings;
mod shared;
mod snapshot;
mod spi_nor;
pub mod stack;
pub mod statefile;
mod step_insn;
mod stub_r2;
mod tick;
mod timer;
mod timer_clock;
pub mod trust;
mod watchdog;

pub use bare::{BareEnd, BareMachine, BareRun, READ_WINDOW, READ_WINDOW_LEN, counted_value};
pub use board::GENERIC_ID;
pub use board::pm_peer::{AnswerDef, Graded, Masked, PmPeer};
pub use board::{
    After, Board, Boot, Build, Check, Cited, DELL_ID, DdcRx, Decision, Delivery, Device, Dma, Effect, EventDef, Events,
    FlashGeometry, Harness, Hooks, Identify, Interrupt, KeyOp, Match, MemoryWindow, Mode, Order, OsdStart, Quirk,
    RamPatch, RegValue, Region, RegisterTable, SCHEMA, SIGNAL_SETS, Status, detect, embedded, embedded_ids,
};
pub use boot::registers_path;
pub use call_report::{CallEnd, CallObservation, CallOptions, StackStore};
pub use consts::*;
pub use dcache::{DcacheConfig, DcacheReport};
pub use ddc_host::{DdcHost, Reply as DdcReply};
pub use ddc_map::DdcMap;
pub use dell_pm::{
    ApState, Button, DellPm, DellPmConfig, DellSystem, EVENT_STEPS, HOLES, Input, Link, Outputs, PM_BANKS, PM_CLOSED,
    PM_FENCE, PmEeprom, STANDBY_SPIN, code_images, read_holed,
};
pub use dma::{DmaEntry, DmaState, FlashGuard};
pub use edid_sram::{EDID_DEFAULT_IDS, EDID_DEFAULTS};
pub use effects::EffectsConfig;
pub use emu_devices::gop::{Gop, Screen};
pub use emu_devices::spi_nor::{FlashEvent, FlashOp, Outcome as FlashOutcome};
pub use emu_devices::stub_r2::{Acknowledged as R2Acknowledged, Request as R2Request};
pub use emu_devices::timer_block::Delay as TimerDelay;
pub use engine_view::EngineView;
pub use exception_frame::{EXCEPTION_FRAME_SIZE, ExceptionFrame};
pub use fields::digest;
pub use flash_scratch::{BootVerdict, HIGH_FLASH, ScratchFlash};
pub use hookctx::HookCtx;
pub use irq::IRQ_SOURCES;
pub use jitter::JitterConfig;
pub use machine::Machine;
pub use observe::{
    DEFAULT_HIT_CAP, RegUse, TraceRec, WATCH_NO_TICK, WATCH_READ, WATCH_WRITE, Watch, WatchAction, WatchHit,
    XC_UNSELECTED, XcAccess, error_class,
};
pub use pm_link::PmStatus;
pub use regtable::TableRow;
pub use session::{KEY_XDATA, MODULE_LOAD, PM_READ, RunEnd, STANDBY, Session};
pub use settings::{
    NAMES as SETTING_NAMES, PRESETS, SETTINGS_SCHEMA, SMART_HDR, Settings, attach_settings, settings_store,
};
pub use snapshot::dram_pages;
pub use spi_nor::{FlashCall, FlashModel};
pub use stack::{StackConfig, StackRegion, StackReport};
pub use stub_r2::R2_IRQ;
pub use trust::{TrustConfig, TrustReport};
