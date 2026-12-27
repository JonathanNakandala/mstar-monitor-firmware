//! The winit application and the softbuffer presenter.

use crate::native_menu::NativeMenu;
use crate::translate::{key_input, mouse_input, move_input};
use emu_window::app::{App, Flow};
use emu_window::frame::Frame;
use emu_window::input::Input;
use emu_window::present::Presenter;
use emu_window::scale::{Placement, ViewScale, render};
use emu_window::sim::{Painter, Sim};
use std::num::NonZeroU32;
use std::path::Path;
use std::rc::Rc;
use std::time::{Duration, Instant};
use winit::application::ApplicationHandler;
use winit::dpi::{PhysicalPosition, PhysicalSize};
use winit::event::{MouseButton, WindowEvent};
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop};
use winit::keyboard::PhysicalKey;
use winit::window::{Window, WindowId};

mod menu_glue;

type Surf = softbuffer::Surface<Rc<Window>, Rc<Window>>;

/// How the window runs.
#[derive(Clone, Copy, Debug, Default)]
pub struct Options {
    /// Close the window by itself after this many redraws (a smoke test); `None`: run until it is closed.
    pub exit_after_frames: Option<u32>,
    /// Frames per second cap (0: no cap).
    pub max_fps: u32,
    /// Use the system's menu bar where there is one (macOS); otherwise, or if false, the window draws its own menu bar.
    pub native_menu: bool,
    /// Print one line per key, focus and click event to stderr (what the window received and what it made of it).
    pub debug_keys: bool,
}

/// Loads an image, with a settings profile or none, into a new loop (the menu's `Select Firmware Image` and
/// `Settings Profile`); the window swaps it in.
pub type Loader<S, P> = Box<dyn FnMut(&Path, Option<&Path>) -> Result<App<S, P>, String>>;

/// Frames between looks at the menu state (a halt or a report changes it without an input).
const MENU_EVERY: u32 = 15;

struct Out<'a> {
    surface: &'a mut Surf,
    window: &'a Window,
    view: ViewScale,
}

impl Presenter for Out<'_> {
    fn present(&mut self, f: &Frame) -> Result<(), String> {
        let win = self.window.inner_size();
        let (Some(w), Some(h)) = (NonZeroU32::new(win.width), NonZeroU32::new(win.height)) else { return Ok(()) };
        let place = Placement::new(self.view, (win.width, win.height), (f.w, f.h), self.window.scale_factor());
        self.surface.resize(w, h).map_err(|e| e.to_string())?;
        let mut buf = self.surface.buffer_mut().map_err(|e| e.to_string())?;
        render(f, &place, self.view.smooth, &mut buf, win.width as usize, win.height as usize); // 0x00RRGGBB per pixel
        buf.present().map_err(|e| e.to_string())
    }

    fn set_title(&mut self, t: &str) {
        self.window.set_title(t);
    }
}

struct Backend<S: Sim, P: Painter> {
    app: App<S, P>,
    opts: Options,
    window: Option<Rc<Window>>,
    surface: Option<Surf>,
    mouse: PhysicalPosition<f64>,
    frames: u32,
    next: Instant,
    error: Option<String>,
    reported: Option<std::path::PathBuf>,
    loader: Option<Loader<S, P>>,
    native: Option<NativeMenu>,
    /// The zoom the window was last sized for.
    applied: ViewScale,
    /// Start of the run: the clock of the `--debug-keys` lines.
    started: Instant,
}

impl<S: Sim, P: Painter> Backend<S, P> {
    /// Where the frame is in the window now (the mouse and the picture use the same placement).
    fn placement(&self) -> Placement {
        let Some(w) = &self.window else { return Placement::new(ViewScale::default(), (1, 1), (1, 1), 1.0) };
        let (fw, fh) = self.app.window_size();
        let win = w.inner_size();
        Placement::new(self.app.view_scale(), (win.width, win.height), (fw as usize, fh as usize), w.scale_factor())
    }

    fn input(&mut self, el: &ActiveEventLoop, i: Input) {
        match self.app.on_input(i) {
            Ok(Flow::Exit) => el.exit(),
            Ok(Flow::Continue) => {}
            Err(e) => self.fail(el, e),
        }
        self.after(el);
    }

    fn fail(&mut self, el: &ActiveEventLoop, e: String) {
        self.error = Some(e);
        el.exit();
    }

    fn redraw(&mut self, el: &ActiveEventLoop) {
        let view = self.app.view_scale();
        let (Some(window), Some(surface)) = (self.window.clone(), self.surface.as_mut()) else { return };
        let r = self.app.tick().and_then(|()| self.app.render(&mut Out { surface, window: &window, view }));
        if let Err(e) = r {
            return self.fail(el, e);
        }
        if self.app.report_file() != self.reported.as_deref() {
            self.reported = self.app.report_file().map(std::path::Path::to_path_buf);
            if let Some(p) = &self.reported {
                eprintln!("flight recorder report: {}", p.display());
            }
        }
        if self.opts.debug_keys
            && let Some(n) = self.app.take_press_note()
        {
            eprintln!("[{:.3}s] frame {}: {n}", self.started.elapsed().as_secs_f64(), self.frames);
        }
        self.menu_frame();
        self.frames += 1;
        if self.opts.exit_after_frames.is_some_and(|n| self.frames >= n) {
            el.exit();
        }
    }
}

impl<S: Sim, P: Painter> ApplicationHandler for Backend<S, P> {
    fn resumed(&mut self, el: &ActiveEventLoop) {
        if self.window.is_some() {
            return;
        }
        let (w, h) = self.app.window_size();
        // The size asked for is in logical points (zoom times the frame), so on Retina the window is as large as on a normal
        // screen and has more pixels; fit mode fills whatever size the user drags the window to.
        let dpi = el.primary_monitor().map_or(1.0, |m| m.scale_factor());
        let (pw, ph) = self.app.view_scale().wanted_size((w as usize, h as usize), dpi).unwrap_or((w as u32, h as u32));
        let attrs = Window::default_attributes()
            .with_title("emu OSD")
            .with_resizable(true)
            .with_inner_size(PhysicalSize::new(pw, ph));
        let made = el.create_window(attrs).map_err(|e| e.to_string()).map(Rc::new).and_then(|win| {
            let ctx = softbuffer::Context::new(win.clone()).map_err(|e| e.to_string())?;
            let surf = softbuffer::Surface::new(&ctx, win.clone()).map_err(|e| e.to_string())?;
            Ok((win, surf))
        });
        match made {
            Ok((win, surf)) => {
                if self.opts.debug_keys {
                    eprintln!(
                        "window created: {:?} physical pixels, scale factor {}",
                        win.inner_size(),
                        win.scale_factor()
                    );
                }
                self.window = Some(win);
                self.surface = Some(surf);
                self.applied = self.app.view_scale();
                self.start_menu();
            }
            Err(e) => self.fail(el, format!("window: {e}")),
        }
    }

    fn window_event(&mut self, el: &ActiveEventLoop, _: WindowId, ev: WindowEvent) {
        match ev {
            WindowEvent::CloseRequested => self.input(el, Input::Close),
            WindowEvent::Focused(false) => {
                if self.opts.debug_keys {
                    eprintln!("focus: lost (held keys are let go)");
                }
                self.input(el, Input::FocusLost);
            }
            WindowEvent::KeyboardInput { event, .. } => {
                let i = key_input(&event.logical_key, event.state, event.repeat);
                if self.opts.debug_keys {
                    let phys = match event.physical_key {
                        PhysicalKey::Code(c) => format!("{c:?}"),
                        PhysicalKey::Unidentified(u) => format!("{u:?}"),
                    };
                    eprintln!(
                        "[{:.3}s] frame {}: key: logical={:?} physical={phys} state={:?} repeat={} -> input={i:?}",
                        self.started.elapsed().as_secs_f64(),
                        self.frames,
                        event.logical_key,
                        event.state,
                        event.repeat
                    );
                }
                if let Some(i) = i {
                    self.input(el, i);
                }
            }
            WindowEvent::Focused(true) if self.opts.debug_keys => eprintln!("focus: gained"),
            WindowEvent::CursorMoved { position, .. } => {
                self.mouse = position;
                let place = self.placement();
                self.input(el, move_input(position, &place));
            }
            WindowEvent::MouseInput { state, button: MouseButton::Left, .. } => {
                let place = self.placement();
                let i = mouse_input(state, MouseButton::Left, self.mouse, &place);
                if self.opts.debug_keys {
                    let at = i.and_then(|i| match i {
                        Input::MouseDown(x, y) | Input::MouseUp(x, y) => Some((x, y)),
                        _ => None,
                    });
                    let hit = at.and_then(|(x, y)| self.app.button_label_at(x, y));
                    eprintln!(
                        "click: {state:?} at physical {:?} placement {place:?} -> {i:?} button {hit:?}",
                        self.mouse
                    );
                }
                if let Some(i) = i {
                    self.input(el, i);
                }
            }
            WindowEvent::RedrawRequested => self.redraw(el),
            _ => {}
        }
    }

    fn about_to_wait(&mut self, el: &ActiveEventLoop) {
        self.poll_menu(el);
        let Some(w) = &self.window else { return };
        if self.opts.max_fps == 0 {
            el.set_control_flow(ControlFlow::Poll);
            return w.request_redraw();
        }
        let now = Instant::now();
        if now >= self.next {
            self.next = now + Duration::from_secs(1) / self.opts.max_fps;
            w.request_redraw();
        }
        el.set_control_flow(ControlFlow::WaitUntil(self.next));
    }
}

/// Runs the window until it is closed (or `exit_after_frames` redraws); must be called on the main thread.
///
/// # Errors
/// No event loop or window could be made, or the emulator or the presenter failed.
pub fn run<S: Sim, P: Painter>(app: App<S, P>, opts: Options) -> Result<(), String> {
    run_with(app, opts, None)
}

/// As [`run`], with a `loader` the menu's `Select Firmware Image` uses to build a new loop (the app should then say
/// `set_can_switch(true)`).
///
/// # Errors
/// As [`run`].
pub fn run_with<S: Sim, P: Painter>(
    mut app: App<S, P>,
    opts: Options,
    loader: Option<Loader<S, P>>,
) -> Result<(), String> {
    app.set_can_switch(loader.is_some());
    let el = EventLoop::new().map_err(|e| format!("event loop: {e}"))?;
    let mut b = Backend {
        app,
        opts,
        window: None,
        surface: None,
        mouse: PhysicalPosition::new(0.0, 0.0),
        frames: 0,
        next: Instant::now(),
        error: None,
        reported: None,
        loader,
        native: None,
        applied: ViewScale::default(),
        started: Instant::now(),
    };
    el.run_app(&mut b).map_err(|e| e.to_string())?;
    b.error.map_or(Ok(()), Err)
}
