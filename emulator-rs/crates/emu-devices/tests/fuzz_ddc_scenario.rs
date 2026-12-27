//! Fuzz: DDC framing and reply parsing, the wire engine, and scenario compilation from mutated spec rows. Seeded
//! generator, no dependency; `FUZZ_CASES` scales the run (default 64). The only claim is "no panic, and the stated
//! invariants hold": a refusal is an `Err`, never a crash.
#![allow(
    clippy::unwrap_used,
    clippy::panic,
    clippy::cast_possible_truncation,
    clippy::indexing_slicing,
    clippy::cast_precision_loss
)]

use emu_devices::ddc::{self, MAX_PAYLOAD, Reply};
use emu_devices::ddcwire::{WINDOW, WireConfig, WireEngine, WireMode};
use emu_devices::scenario::{Options, Scenario, Spec};

struct Rng(u64);

impl Rng {
    fn new(case: u64, salt: u64) -> Self {
        Self(salt ^ (case + 1).wrapping_mul(0x9E37_79B9_7F4A_7C15))
    }

    fn next(&mut self) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0
    }

    fn below(&mut self, n: usize) -> usize {
        (self.next() >> 11) as usize % n.max(1)
    }

    fn bytes(&mut self, n: usize) -> Vec<u8> {
        (0..n).map(|_| self.next() as u8).collect()
    }
}

fn cases() -> u64 {
    std::env::var("FUZZ_CASES").ok().and_then(|v| v.parse().ok()).unwrap_or(64)
}

#[test]
fn fuzz_request_then_parse_round_trips_and_the_checksum_xors_everything() {
    for case in 0..cases() {
        let mut r = Rng::new(case, 1);
        let n = r.below(MAX_PAYLOAD + 8);
        let payload = r.bytes(n);
        match ddc::request(&payload) {
            Ok(frame) => {
                assert!(n <= MAX_PAYLOAD, "case {case}: an oversize payload was framed");
                assert_eq!(frame.len(), n + 2);
                assert_eq!(frame[0], 0x80 | n as u8);
                assert_eq!(frame.iter().fold(ddc::DISPLAY ^ ddc::HOST, |c, b| c ^ b), 0, "xor over the frame is 0");
                let back = Reply::parse(&frame).unwrap();
                assert_eq!((back.data, back.checksum), (payload, frame.last().copied()));
            }
            Err(_) => assert!(n > MAX_PAYLOAD, "case {case}: a legal payload of {n} was refused"),
        }
    }
}

#[test]
fn fuzz_reply_parse_never_panics_and_agrees_with_the_length_byte() {
    for case in 0..cases() * 8 {
        let mut r = Rng::new(case, 2);
        let raw = {
            let n = r.below(160);
            r.bytes(n)
        };
        match Reply::parse(&raw) {
            Ok(p) => {
                let n = usize::from(raw[0] & 0x7F);
                assert_eq!(p.data, raw[1..=n]);
                assert_eq!(p.checksum, raw.get(n + 1).copied());
            }
            Err(_) => assert!(raw.is_empty() || raw.len() <= usize::from(raw[0] & 0x7F), "case {case}"),
        }
    }
}

#[test]
fn fuzz_register_handles_and_banks_never_wrap_into_a_panic() {
    for case in 0..cases() * 64 {
        let mut r = Rng::new(case, 3);
        let handle = r.next() as u32;
        let addr = r.next() as u32;
        let _ = ddc::bank_of(addr);
        match ddc::register_address(handle) {
            None => assert_eq!(handle & 0x7F_FF00, 0),
            Some(a) => assert_ne!(handle & 0x7F_FF00, 0, "bank 0 handles are skipped: {a:#x}"),
        }
    }
}

#[test]
fn fuzz_wire_engine_lengths_determinism_and_the_clean_path() {
    for case in 0..cases() {
        let mut r = Rng::new(case, 4);
        let mode = if r.below(2) == 0 { WireMode::Preloaded } else { WireMode::ByteFed };
        let config = WireConfig {
            mode,
            byte_time_us: 22.5 + r.below(70) as f64,
            latency_us: r.below(40) as f64,
            jitter_us: r.below(40) as f64,
            refill_margin_bytes: r.below(WINDOW + 8) as u32,
            seed: r.next(),
        };
        let reply = {
            let n = r.below(200);
            r.bytes(n)
        };
        let length = if r.below(3) == 0 { Some(r.below(300)) } else { None };
        let (mut a, mut b) = (WireEngine::new(config), WireEngine::new(config));
        let out = a.transmit(&reply, length);
        assert_eq!(out.len(), length.unwrap_or(reply.len()), "case {case}");
        assert_eq!(out, b.transmit(&reply, length), "case {case}: same seed, same bytes");
        // With no latency or jitter nothing is late: a preloaded reply under one window comes out verbatim.
        let clean = WireConfig { latency_us: 0.0, jitter_us: 0.0, mode: WireMode::Preloaded, ..config };
        let short = &reply[..reply.len().min(WINDOW - 1)];
        assert_eq!(WireEngine::new(clean).transmit(short, None), short, "case {case}");
    }
}

fn spec_text() -> String {
    let p = concat!(env!("CARGO_MANIFEST_DIR"), "/../../data/input-model/hdmi_input.json");
    std::fs::read_to_string(p).unwrap()
}

fn mutate(r: &mut Rng, text: &str) -> String {
    let mut b = text.as_bytes().to_vec();
    for _ in 0..=r.below(6) {
        if b.is_empty() {
            b.push(b'0');
        }
        let i = r.below(b.len());
        match r.below(4) {
            0 => b[i] = b"{}[],:\"0189-.ntf \\"[r.below(18)],
            1 => b.truncate(i.max(1)),
            2 => drop(b.drain(i..(i + r.below(200)).min(b.len()))),
            _ => b.insert(i, b"0123456789{}[]\""[r.below(15)]),
        }
    }
    String::from_utf8_lossy(&b).into_owned()
}

#[test]
fn fuzz_mutated_spec_text_parses_or_is_refused_and_compiles_without_panic() {
    let text = spec_text();
    let base = Spec::from_json(&text).unwrap();
    let ids: Vec<String> = base.scenarios.iter().map(|s| s.id.clone()).collect();
    for case in 0..cases() {
        let mut r = Rng::new(case, 5);
        let Ok(spec) = Spec::from_json(&mutate(&mut r, &text)) else { continue };
        let pick: Vec<&str> = (0..=r.below(3)).map(|_| ids[r.below(ids.len())].as_str()).collect();
        let options = Options {
            rx: r.below(3) as u32,
            switch_at: r.next() as u32 % 50_000,
            rearm_ticks: [None, Some(0), Some(17)][r.below(3)],
            level_event: r.below(2) == 0,
            pixel_factor: [None, Some(0), Some(1), Some(2)][r.below(4)],
            ..Options::default()
        };
        let _ = Scenario::new(&spec, &pick, &options);
    }
}

#[test]
fn fuzz_random_row_ids_and_options_on_the_embedded_spec_are_ok_or_invalid_argument() {
    let ids: Vec<String> = Spec::embedded().unwrap().scenarios.iter().map(|s| s.id.clone()).collect();
    for case in 0..cases() {
        let mut r = Rng::new(case, 6);
        let junk = format!("{:x}", r.next());
        let mut pick: Vec<&str> = (0..r.below(5)).map(|_| ids[r.below(ids.len())].as_str()).collect();
        let has_junk = r.below(4) == 0;
        if has_junk {
            pick.push(&junk);
        }
        let options =
            Options { rx: r.below(2) as u32, rearm_ticks: [None, Some(1), Some(17)][r.below(3)], ..Options::default() };
        let built = Scenario::from_embedded(&pick, &options);
        if has_junk {
            assert!(built.is_err(), "case {case}: unknown row {junk} accepted");
        } else if let Ok(s) = built {
            let _ = s.plan().rows.len();
            let _ = s.start();
        }
    }
}
