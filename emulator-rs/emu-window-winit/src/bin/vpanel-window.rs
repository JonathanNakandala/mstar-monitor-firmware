//! `vpanel-window`: the virtual panel live in a window. Keys: space pause, `.` one update while paused, left/right
//! square speed, up/down square size, Esc or q quit. A simulation, not a measurement.

#![allow(clippy::cast_precision_loss)]

use std::num::NonZeroU32;
use std::process::ExitCode;
use std::rc::Rc;
use std::sync::Arc;
use std::time::{Duration, Instant};

use clap::Parser;
use emu_window::frame::Frame;
use emu_window::scale::{Placement, ViewScale, render};
use vpanel::cli::Common;
use vpanel::live::{self, Ahead, Ask, Progress, Stage};
use winit::application::ApplicationHandler;
use winit::dpi::LogicalSize;
use winit::event::{ElementState, WindowEvent};
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop};
use winit::keyboard::{Key, NamedKey};
use winit::window::{Window, WindowId};

/// Time of one update at 60 per second.
const PERIOD: Duration = Duration::from_micros(16_667);

/// The virtual panel, live.
#[derive(Parser, Debug)]
struct Cli {
    #[command(flatten)]
    common: Common,
    /// Close after this many redraws (a smoke test), and report what the window did.
    #[arg(long)]
    exit_after: Option<u64>,
    /// Give up after this many seconds, whatever the window is doing: report where it stood and exit with code 3
    /// [default with --exit-after: 60 plus a tenth of the redraw count; otherwise none].
    #[arg(long)]
    time_limit: Option<u64>,
}

struct App {
    pictures: Ahead<Frame>,
    exit_after: Option<u64>,
    window: Option<Rc<Window>>,
    surface: Option<softbuffer::Surface<Rc<Window>, Rc<Window>>>,
    canvas: Option<Frame>,
    paused: bool,
    step: bool,
    next: Instant,
    started: Option<Instant>,
    shown: u64,
    redraws: u64,
    /// Time spent waiting for the next picture and in `draw` (the two overlap with the making of pictures).
    spent: [Duration; 2],
    error: Option<String>,
    progress: Arc<Progress>,
}

impl App {
    fn advance(&mut self) -> Result<(), String> {
        if !self.paused || self.step || self.canvas.is_none() {
            self.step = false;
            match self.pictures.next(!self.paused)? {
                Some(canvas) => {
                    self.canvas = Some(canvas);
                    self.shown += 1;
                    self.started.get_or_insert_with(Instant::now);
                }
                None => self.paused = true,
            }
        }
        Ok(())
    }

    fn rate(&self) -> f64 {
        let seconds = self.started.map_or(0.0, |s| s.elapsed().as_secs_f64());
        if seconds > 0.0 { self.shown.saturating_sub(1) as f64 / seconds } else { 0.0 }
    }

    fn draw(&mut self) -> Result<(), String> {
        let (Some(window), Some(surface), Some(f)) = (&self.window, self.surface.as_mut(), &self.canvas) else {
            return Ok(());
        };
        let size = window.inner_size();
        let (Some(w), Some(h)) = (NonZeroU32::new(size.width), NonZeroU32::new(size.height)) else { return Ok(()) };
        let view = ViewScale::default();
        let place = Placement::new(view, (size.width, size.height), (f.w, f.h), window.scale_factor());
        surface.resize(w, h).map_err(|e| e.to_string())?;
        let mut buffer = surface.buffer_mut().map_err(|e| e.to_string())?;
        render(f, &place, false, &mut buffer, size.width as usize, size.height as usize);
        buffer.present().map_err(|e| e.to_string())
    }

    fn redraw(&mut self, el: &ActiveEventLoop) {
        let start = Instant::now();
        let stepped = self.advance();
        let advanced = Instant::now();
        if let Err(e) = stepped.and_then(|()| self.draw()) {
            self.error = Some(e);
            return el.exit();
        }
        self.spent[0] += advanced - start;
        self.spent[1] += advanced.elapsed();
        self.redraws += 1;
        self.progress.redrawn(self.redraws, self.shown, self.paused);
        if self.exit_after.is_some() && self.redraws.is_multiple_of(30) {
            eprintln!(
                "redraws {} updates {} paused {} wait {:?} draw {:?}",
                self.redraws, self.shown, self.paused, self.spent[0], self.spent[1]
            );
        }
        if let Some(w) = &self.window
            && self.shown.is_multiple_of(30)
        {
            let state = if self.paused { "paused" } else { "running" };
            w.set_title(&format!("virtual panel (simulation) - {state} - {:.0} updates/s of 60", self.rate()));
        }
        if self.exit_after.is_some_and(|n| self.redraws >= n) {
            el.exit();
        }
    }

    fn key(&mut self, el: &ActiveEventLoop, key: &Key) {
        match key {
            Key::Named(NamedKey::Escape) => el.exit(),
            Key::Named(NamedKey::Space) => self.paused = !self.paused,
            Key::Named(NamedKey::ArrowLeft) => self.pictures.tell(Ask::Square(0, -2)),
            Key::Named(NamedKey::ArrowRight) => self.pictures.tell(Ask::Square(0, 2)),
            Key::Named(NamedKey::ArrowUp) => self.pictures.tell(Ask::Square(40, 0)),
            Key::Named(NamedKey::ArrowDown) => self.pictures.tell(Ask::Square(-40, 0)),
            Key::Character(c) if c.as_str() == "q" => el.exit(),
            Key::Character(c) if c.as_str() == "." => self.step = true,
            _ => {}
        }
    }
}

impl ApplicationHandler for App {
    fn resumed(&mut self, el: &ActiveEventLoop) {
        self.progress.stage(Stage::Opening);
        if let Err(e) = self.advance() {
            self.error = Some(e);
            return el.exit();
        }
        let (w, h) = self.canvas.as_ref().map_or((960, 540), |f| (f.w as u32, f.h as u32));
        // Fit a normal laptop screen; the window can be resized.
        let k = (1440.0 / f64::from(w)).min(1.0);
        let attributes = Window::default_attributes()
            .with_title("virtual panel (simulation)")
            .with_inner_size(LogicalSize::new(f64::from(w) * k, f64::from(h) * k));
        let made = el.create_window(attributes).map(Rc::new).map_err(|e| e.to_string()).and_then(|win| {
            let context = softbuffer::Context::new(win.clone()).map_err(|e| e.to_string())?;
            let surface = softbuffer::Surface::new(&context, win.clone()).map_err(|e| e.to_string())?;
            Ok((win, surface))
        });
        match made {
            Ok((win, surface)) => {
                (self.window, self.surface) = (Some(win), Some(surface));
                self.progress.stage(Stage::Running);
            }
            Err(e) => {
                self.error = Some(e);
                el.exit();
            }
        }
    }

    fn window_event(&mut self, el: &ActiveEventLoop, _: WindowId, event: WindowEvent) {
        match event {
            WindowEvent::CloseRequested => el.exit(),
            WindowEvent::KeyboardInput { event, .. } if event.state == ElementState::Pressed => {
                self.key(el, &event.logical_key);
            }
            WindowEvent::RedrawRequested => self.redraw(el),
            _ => {}
        }
    }

    fn about_to_wait(&mut self, el: &ActiveEventLoop) {
        let now = Instant::now();
        if now >= self.next {
            // Never faster than 60 per second; when slower, run flat out.
            self.next = (self.next + PERIOD).max(now);
            if let Some(w) = &self.window {
                w.request_redraw();
            }
        }
        el.set_control_flow(ControlFlow::WaitUntil(self.next));
    }
}

fn run(cli: &Cli) -> Result<(), String> {
    let progress = Arc::new(Progress::default());
    // Held until the run is over: dropping it stands the watchdog down.
    let _watchdog = live::time_limit(cli.time_limit, cli.exit_after).map(|limit| {
        live::watchdog(limit, Arc::clone(&progress), move |state| {
            eprintln!("vpanel-window: time limit of {} s reached: {state}", limit.as_secs());
            std::process::exit(3);
        })
    });
    let common = cli.common.clone();
    let (provenance, pictures) = Ahead::start(move || {
        let mut session = common.session()?;
        let provenance = session.provenance().to_vec();
        Ok((provenance, move |ask| match ask {
            Ask::Next => Some(session.step().map(|u| u.map(|u| u.canvas))),
            Ask::Square(size, speed) => {
                session.adjust_square(size, speed);
                None
            }
        }))
    })?;
    for line in provenance {
        println!("{line}");
    }
    let mut app = App {
        pictures,
        exit_after: cli.exit_after,
        window: None,
        surface: None,
        canvas: None,
        paused: false,
        step: false,
        next: Instant::now(),
        started: None,
        shown: 0,
        redraws: 0,
        spent: [Duration::ZERO; 2],
        error: None,
        progress,
    };
    let el = EventLoop::new().map_err(|e| e.to_string())?;
    el.run_app(&mut app).map_err(|e| e.to_string())?;
    println!("RATE: {} UPDATES SHOWN, {:.1} PER SECOND IN THE WINDOW", app.shown, app.rate());
    app.error.map_or(Ok(()), Err)
}

fn main() -> ExitCode {
    match run(&Cli::parse()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("vpanel-window: {e}");
            ExitCode::FAILURE
        }
    }
}
