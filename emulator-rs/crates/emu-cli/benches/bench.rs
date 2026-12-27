//! Std-only benchmark harness (criterion is not in the offline registry):
//! `cargo bench --locked --offline -p emu-cli`. Prints a table of best and median wall-clock times over a few runs.
//! Firmware workloads need the flash dump (`BENCH_FLASH`, default `firmware-library/UP2718Q-full-1.bin`) and skip without it.
//! `BENCH_RUNS` (default 3) sets the repeats of the cheap workloads; the boot is always timed `BENCH_BOOTS` (default 3) times.
//! `BENCH_ONLY=<text>` runs only the workloads whose name contains it (the boot always runs: the rest builds on it).
#![allow(clippy::too_many_lines)]
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::print_stdout,
    clippy::indexing_slicing,
    clippy::cast_precision_loss
)]

use emu_aeon_decode::decode;
use emu_core::{Addr, Width};
use emu_devices::inputsignal::displayport_4k60;
use emu_i8051::pm_scenarios::{Windows, scenarios};
use emu_machine::{BOOT_LIMIT, MAIN_LOOP, Machine, Phase, Session};
use std::hint::black_box;
use std::path::PathBuf;
use std::time::{Duration, Instant};

struct Bench {
    only: Option<String>,
    runs: usize,
    rows: Vec<Row>,
}

struct Row {
    name: &'static str,
    work: f64,
    unit: &'static str,
    times: Vec<Duration>,
}

impl Row {
    fn print(&self) {
        let mut t = self.times.clone();
        t.sort();
        let (best, median) = (t[0], t[t.len() / 2]);
        let rate = if self.unit == "op" {
            format!("{:.0} op/s", 1.0 / best.as_secs_f64())
        } else {
            format!("{:.2} M{}/s", self.work / best.as_secs_f64() / 1e6, self.unit)
        };
        println!(
            "{:<58} {:>10.3} ms {:>10.3} ms {:>16}",
            self.name,
            best.as_secs_f64() * 1e3,
            median.as_secs_f64() * 1e3,
            rate
        );
    }
}

impl Bench {
    /// Times `f` (it returns the amount of work it did, in `unit`s) `runs` times and records the row, unless the
    /// `BENCH_ONLY` filter leaves the name out.
    fn run(&mut self, name: &'static str, unit: &'static str, runs: usize, mut f: impl FnMut() -> f64) {
        if self.only.as_deref().is_some_and(|o| !name.contains(o)) {
            return;
        }
        let mut work = 0.0;
        let times = (0..runs.max(1))
            .map(|_| {
                let start = Instant::now();
                work = black_box(f());
                start.elapsed()
            })
            .collect();
        let row = Row { name, work, unit, times };
        row.print();
        self.rows.push(row);
    }

    fn cheap(&mut self, name: &'static str, unit: &'static str, f: impl FnMut() -> f64) {
        self.run(name, unit, self.runs, f);
    }
}

fn env_n(name: &str, default: usize) -> usize {
    std::env::var(name).ok().and_then(|v| v.parse().ok()).unwrap_or(default)
}

fn flash_path() -> Option<PathBuf> {
    if let Ok(p) = std::env::var("BENCH_FLASH") {
        return Some(PathBuf::from(p));
    }
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).ancestors().nth(3)?;
    let p = root.join("firmware-library/UP2718Q-full-1.bin");
    p.is_file().then_some(p)
}

fn main() {
    let runs = env_n("BENCH_RUNS", 3);
    println!("{:<58} {:>13} {:>13} {:>16}", "workload", "best", "median", "rate");
    let Some(path) = flash_path() else {
        println!("SKIP: no flash dump (set BENCH_FLASH); only the PM and bus workloads would need it too");
        return;
    };
    let flash = emu_core::dump::read(path).unwrap();
    let mut b = Bench { only: std::env::var("BENCH_ONLY").ok(), runs, rows: Vec::new() };

    // Decoder: a linear walk over 2 MiB of the code area (undecodable bytes advance by one, as the vendor listing).
    let (from, to) = (0x100usize, 0x20_0100usize);
    b.cheap("decoder: linear walk, 2 MiB of code", "insn", || {
        let (mut off, mut n) = (from, 0u64);
        while off < to {
            let (_, len) = decode(Addr::new(off as u32), &flash[off..off + 4]).unwrap();
            off += len;
            n += 1;
        }
        n as f64
    });

    // Executor from reset (block cache cold, then filling): 2,000,000 instructions.
    b.cheap("executor: 2M instructions from reset (incl. build)", "insn", || {
        let mut m = Machine::from_flash(&flash).unwrap();
        m.step(2_000_000).unwrap();
        2e6
    });

    // Boot to the application entry (the headline number; reference emulator: 9.2 s). The machine is kept for the rest.
    let mut kept = None;
    let boots = env_n("BENCH_BOOTS", 3);
    let saved = b.only.take();
    b.run("boot to the application entry (incl. build)", "insn", boots, || {
        let mut machine = Machine::from_flash(&flash).unwrap();
        machine.run_to_phase(Phase::App).unwrap();
        let n = machine.cpu.icount as f64;
        kept = Some(machine);
        n
    });
    b.only = saved;
    let mut m = kept.unwrap();
    println!(
        "boot translated {} distinct instructions (the decode work a persistent block cache could save)",
        m.cpu.executed_len()
    );

    // Executor steady state: the application's hot loops after the entry, block cache warm (hit path).
    b.cheap("executor: 5M instructions after entry (cache warm)", "insn", || {
        let before = m.cpu.icount;
        m.step(5_000_000).unwrap();
        (m.cpu.icount - before) as f64
    });

    // Snapshot and restore of the whole machine at that point.
    let mut snap = Vec::new();
    b.run("snapshot (state incl. DRAM pages)", "op", runs * 4, || {
        snap = m.snapshot();
        1.0
    });
    b.run("restore", "op", runs * 4, || {
        m.restore(&snap).unwrap();
        1.0
    });

    // Bus: 4,000,000 word accesses through the memory map, to the stack in DRAM.
    let sp = m.cpu.r[1] & !3;
    let n = 4_000_000u32;
    b.cheap("bus: DRAM word write+read (4M pairs)", "acc", || {
        let mut sum = 0u32;
        for i in 0..n {
            let a = Addr::new(sp.wrapping_sub((i & 0xFF) * 4));
            m.map.write(a, Width::Word, i).unwrap();
            sum = sum.wrapping_add(m.map.read(a, Width::Word).unwrap());
        }
        black_box(sum);
        f64::from(n) * 2.0
    });

    // Register path, strict table. A poll limit of 100,000 reads without a write stops the run with an error, so the
    // read loops write another register now and then (as a polling loop does with its work in between).
    let (reg, other, fixed) = (Addr::new(0xA000_5840), Addr::new(0xA000_0705), Addr::new(0xA000_5844));
    m.map.write(reg, Width::Half, 0x1234).unwrap();
    assert_eq!(m.map.read(reg, Width::Half).unwrap(), 0x1234);
    for (name, addr) in
        [("bus: register half read, plain latch (4M)", reg), ("bus: register half read, rule-owned status (4M)", fixed)]
    {
        b.cheap(name, "acc", || {
            let mut sum = 0u32;
            for i in 0..n {
                if i % 1024 == 0 {
                    m.map.write(other, Width::Byte, i).unwrap();
                }
                sum = sum.wrapping_add(m.map.read(addr, Width::Half).unwrap());
            }
            black_box(sum);
            f64::from(n)
        });
    }
    b.cheap("bus: register half write+read, plain latch (4M pairs)", "acc", || {
        let mut sum = 0u32;
        for i in 0..n {
            m.map.write(reg, Width::Half, i).unwrap();
            sum = sum.wrapping_add(m.map.read(reg, Width::Half).unwrap());
        }
        black_box(sum);
        f64::from(n) * 2.0
    });
    // The poll limit itself: reads with no write at all hit it after 100,000 and fail (the error path, not a hot one).
    b.cheap("bus: register half read past the poll limit (4M, errors)", "acc", || {
        black_box((0..n).filter(|_| m.map.read(reg, Width::Half).is_err()).count());
        f64::from(n)
    });

    // Block cache: the same 5M instructions in chunks of 25,000, with the cache kept (all hits) and emptied before each
    // chunk (a hook removal clears it: every block of the chunk is decoded again). The difference is the miss cost.
    b.cheap("cache: 5M instructions, chunks of 25k, kept (hits)", "insn", || {
        (0..200).for_each(|_| m.step(25_000).unwrap());
        5e6
    });
    b.cheap("cache: same, emptied before each chunk (misses)", "insn", || {
        for _ in 0..200 {
            m.cpu.remove_hook(0);
            m.step(25_000).unwrap();
        }
        5e6
    });

    // The 20,000-tick input-signal run of the differential test (DisplayPort 4k60 overlay), on the stock image and
    // without the state hashing the test does at every pass: boot to the main loop, then the run itself.
    b.run("signal: boot to the main loop + 20,000 ticks, no hashing", "insn", 1, || {
        let mut machine = Machine::from_flash(&flash).unwrap();
        machine.run_until(&[MAIN_LOOP], BOOT_LIMIT).unwrap();
        let mut session = Session::attach(&mut machine, true).unwrap();
        machine.attach_signal(&displayport_4k60());
        session.run(&mut machine, 20_000).unwrap();
        machine.cpu.icount as f64
    });

    // PM 8051 scenarios: the short windows of export_pm.py and the Python defaults.
    let short = Windows {
        boot: 3_000_000,
        idle: 1_000_000,
        held: 2_000_000,
        to_wait: 1_000_000,
        waiting: 300_000,
        woken: 3_000_000,
    };
    let pm = |w: Windows| scenarios(&flash, w).unwrap().iter().map(|s| s.instructions).sum::<u64>() as f64;
    b.cheap("PM: five scenarios, short windows", "insn", || pm(short));
    b.run("PM: five scenarios, Python default windows", "insn", 1, || pm(Windows::default()));
    println!("snapshot size: {} bytes", snap.len());
}
