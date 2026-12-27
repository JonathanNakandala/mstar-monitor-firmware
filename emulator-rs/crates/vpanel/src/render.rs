//! The modelled physics: LED light spread (`fald-sim`, two Gaussians per zone) and the LCD (leak plus gamma), per
//! plane. The LCD answers instantly and there is no overdrive, colour processing or ambient light by default.

use fald_core::Grid;
use fald_sim::optics::{H, Kernel, Optics, W, relative_level, shrink_lut};

use crate::picture::Picture;

/// What a picture puts in front of the LCD, per plane, on the 768x432 simulation grid.
#[derive(Clone, Debug)]
pub struct Cells {
    /// Modelled transmission (with leak), per plane.
    pub lcd: Vec<Vec<f32>>,
    /// Mean input code over 255, per plane.
    pub input: Vec<Vec<f32>>,
}

impl Cells {
    /// The cells of a picture.
    #[must_use]
    pub fn new(picture: &Picture, optics: &Optics) -> Self {
        let lcd_lut = optics.transmission_lut();
        let mut code = [0.0_f32; 256];
        for (i, v) in code.iter_mut().enumerate() {
            *v = i as f32 / 255.0;
        }
        let shrink = |lut: &[f32; 256]| picture.planes.iter().map(|p| shrink_lut(p.data(), lut)).collect();
        let (lcd, input) = std::thread::scope(|s| {
            let lcd = s.spawn(|| shrink(&lcd_lut));
            let input = shrink(&code);
            (join(lcd), input)
        });
        Self { lcd, input }
    }
}

/// The result of a scoped thread; its panic goes on in the caller.
pub(crate) fn join<T>(handle: std::thread::ScopedJoinHandle<'_, T>) -> T {
    handle.join().unwrap_or_else(|p| std::panic::resume_unwind(p))
}

/// Luminance on the screen, per plane: what a white pixel of that value would show, in cd/m2.
#[must_use]
pub fn screen(cells: &Cells, duty: &Grid, optics: &Optics, kernel: &Kernel) -> Vec<Vec<f32>> {
    let light = kernel.spread(&relative_level(duty));
    let (peak, ambient) = (optics.peak as f32, optics.ambient as f32);
    cells.lcd.iter().map(|t| t.iter().zip(&light).map(|(&t, &l)| peak * l * t + ambient).collect()).collect()
}

/// Numbers from one screen picture.
#[derive(Clone, Copy, Debug, Default)]
pub struct Measures {
    /// Brightest cell, cd/m2.
    pub peak: f32,
    /// Brightest cell where the input is black, cd/m2 (halo).
    pub halo: f32,
    /// Share of the black cells brighter than 0.05 cd/m2.
    pub glow: f32,
    /// Mean light of the cells whose input is at least code 250 (0 if none).
    pub white: f32,
    /// Sum of zone duty over the sum at full drive.
    pub drive: f32,
}

/// The brightest plane of each cell.
#[must_use]
pub fn brightest(planes: &[Vec<f32>]) -> Vec<f32> {
    let mut out = vec![0.0_f32; W * H];
    for p in planes {
        for (o, &v) in out.iter_mut().zip(p) {
            *o = o.max(v);
        }
    }
    out
}

/// Measures of a screen picture.
#[must_use]
pub fn measure(screen: &[Vec<f32>], cells: &Cells, duty: &Grid) -> Measures {
    let lum = brightest(screen);
    let input = brightest(&cells.input);
    let mut m = Measures { drive: duty.sum() as f32 / (duty.len() as f32 * 1600.0), ..Measures::default() };
    let (mut black, mut glowing, mut whites, mut white_sum) = (0_u32, 0_u32, 0_u32, 0.0_f32);
    for (&l, &c) in lum.iter().zip(&input) {
        m.peak = m.peak.max(l);
        if c <= 0.0 {
            black += 1;
            m.halo = m.halo.max(l);
            glowing += u32::from(l > 0.05);
        } else if c >= 250.0 / 255.0 {
            whites += 1;
            white_sum += l;
        }
    }
    m.glow = glowing as f32 / black.max(1) as f32;
    m.white = white_sum / whites.max(1) as f32;
    m
}
