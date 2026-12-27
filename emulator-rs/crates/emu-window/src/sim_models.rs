//! The opt-in models on the real emulator side: the engine picture and what the models found.

use crate::frame::Frame;
use crate::sim::EmuSim;
use emu_machine::{Delivery, EngineView, Screen};

/// Counts of the watchdog's 12 MHz clock in one millisecond.
const COUNTS_PER_MS: u32 = 12_000;

impl EmuSim {
    /// Takes the engine view that was attached at power-on and reads what the boot already stored.
    #[must_use]
    pub fn with_engine(mut self, view: Option<EngineView>) -> Self {
        self.engine = view;
        self.follow_engine();
        self
    }

    /// Moves the run's layer stores into the engine view; remembers that the picture may differ.
    pub(crate) fn follow_engine(&mut self) {
        if let Some(e) = &mut self.engine {
            let wrote = e.note_writes(&mut self.machine);
            let drew = e.trim_commands();
            self.engine_changed |= wrote || drew;
        }
    }

    pub(crate) fn engine_picture(&mut self, size: (usize, usize), background: u32) -> Option<Frame> {
        let (screen, _) = self.engine.as_ref()?.screen(&self.machine);
        self.engine_changed = false;
        Some(fit(&screen, size, background))
    }

    pub(crate) fn models_line(&mut self) -> Option<String> {
        let mut parts = Vec::new();
        if let Some(w) = self.machine.watchdog_state() {
            let ms = (u32::from(w.regs[5]) << 16 | u32::from(w.regs[4])) / COUNTS_PER_MS;
            parts.push(if ms == 0 { "WDOG OFF".into() } else { format!("WDOG {ms}MS FEEDS {}", w.feeds) });
        }
        if let Some(r) = self.machine.dcache_report() {
            parts.push(format!("DCACHE {}", r.findings.len()));
        }
        if let Some(n) = self.engine.as_ref().map(EngineView::gradients).filter(|n| *n > 0) {
            parts.push(format!("ENGINE GRADIENTS {n} (APPROXIMATE)"));
        }
        (!parts.is_empty()).then(|| parts.join(" "))
    }

    pub(crate) fn model_findings(&mut self) -> Vec<String> {
        let mut out = Vec::new();
        let m = &mut self.machine;
        out.push(match m.watchdog_state() {
            None => "WATCHDOG: NOT MODELLED (--watchdog)".into(),
            Some(w) => {
                let ms = (u32::from(w.regs[5]) << 16 | u32::from(w.regs[4])) / COUNTS_PER_MS;
                if ms == 0 {
                    "WATCHDOG: NOT ARMED BY THE FIRMWARE".into()
                } else {
                    format!("WATCHDOG: ARMED, {ms} MS, {} FEEDS, LAST AT INSN {}", w.feeds, w.restarted)
                }
            }
        });
        match m.dcache_report() {
            None => out.push("DATA CACHE: NOT CHECKED (--dcache)".into()),
            Some(r) => out.extend(r.text().lines().map(str::to_owned)),
        }
        match m.trust_report() {
            None => out.push("TRUST: NO REPORT (--trust LO:HI)".into()),
            Some(r) => out.extend(r.text().lines().map(str::to_owned)),
        }
        let delivery = match m.board().interrupt.delivery {
            Delivery::Nested => "NESTED",
            Delivery::Vector => "VECTOR",
        };
        let irq = if m.irq_controller_enabled() { "ON" } else { "OFF (--irq-controller)" };
        out.push(format!("TICK DELIVERY: {delivery}  INTERRUPT CONTROLLER: {irq}"));
        if let Some(e) = &self.engine {
            out.push("2D ENGINE LAYERS:".into());
            out.extend(e.gradient_note().map(|n| n.to_uppercase()));
            out.extend(e.layers().describe().lines().map(str::to_owned));
        }
        out
    }
}

/// The part of `s` that shows something, shrunk by a whole factor to fit `w` x `h` and centred on `background`.
fn fit(s: &Screen, (w, h): (usize, usize), background: u32) -> Frame {
    let mut f = Frame::new(w, h, background);
    let (sw, sh) = (s.width as usize, s.height as usize);
    let (mut x0, mut y0, mut x1, mut y1) = (sw, sh, 0, 0);
    for (i, p) in s.rgba.as_chunks::<4>().0.iter().enumerate() {
        if p[3] != 0 {
            let (x, y) = (i % sw, i / sw);
            (x0, y0, x1, y1) = (x0.min(x), y0.min(y), x1.max(x + 1), y1.max(y + 1));
        }
    }
    if x1 <= x0 || w == 0 || h == 0 {
        return f;
    }
    let (bw, bh) = (x1 - x0, y1 - y0);
    let down = bw.div_ceil(w).max(bh.div_ceil(h)).max(1);
    let (ow, oh) = (bw.div_ceil(down).min(w), bh.div_ceil(down).min(h));
    let bg = [(background >> 16) & 0xFF, (background >> 8) & 0xFF, background & 0xFF];
    for oy in 0..oh {
        for ox in 0..ow {
            let at = 4 * ((y0 + oy * down) * sw + x0 + ox * down);
            let Some(p) = s.rgba.get(at..at + 4) else { continue };
            let a = u32::from(p[3]);
            let mix = |i: usize| (u32::from(p[i]) * a + bg[i] * (255 - a)) / 255;
            f.px[(h - oh) / 2 * w + oy * w + (w - ow) / 2 + ox] = mix(0) << 16 | mix(1) << 8 | mix(2);
        }
    }
    f
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_shown_box_is_shrunk_and_centred() {
        let mut rgba = vec![0u8; 8 * 8 * 4];
        for y in 2..6 {
            for x in 0..8 {
                rgba[(y * 8 + x) * 4..][..4].copy_from_slice(&[255, 0, 0, 255]);
            }
        }
        let f = fit(&Screen { width: 8, height: 8, rgba }, (4, 4), 0);
        assert_eq!(f.px[..4], [0; 4]);
        assert_eq!(f.px[4..12], [0x00FF_0000; 8]);
        assert_eq!(f.px[12..], [0; 4]);
    }

    #[test]
    fn an_empty_screen_is_the_background() {
        let f = fit(&Screen { width: 2, height: 2, rgba: vec![0; 16] }, (2, 2), 7);
        assert_eq!(f.px, [7; 4]);
    }
}
