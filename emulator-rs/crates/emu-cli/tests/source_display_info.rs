//! What the Dell Others > Display Info page shows for each plugged source. Ignored tier: boots the stock dump,
//! skips without it. The page text is vendor output: it is read in memory, only the numbers in it are compared, and the
//! pictures go under `.mstarfw/source_display_info/` (git-ignored). Absolute digests are not pinned (other tasks change the renderer);
//! the relations are: what the page reflects changes the picture, what it does not reflect leaves it equal.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]

use emu_keys::{Driver, Observed, Probe, parse};
use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use emu_osd::log::Entry;
use emu_osd::render::{Renderer, dump};
use emu_osd::res::Resources;
use emu_osd::{OsdMap, hook};
use emu_source::{SourceFile, embedded_map, lower_events};
use std::collections::BTreeMap;

/// Settle until the HDMI 2 lock (tick about 13,000), open the shortcut bar and the main menu, one up to Others (the last
/// entry, however many an HDR source greys out), enter it, enter Display Info, let the page draw. An HDR source takes
/// the same presses: the extra dismissing OK once needed was a press lost in the colour table strobe time-outs.
const KEYS: &str = "wait 20000\nmark settled\ntap ok\nwait 4000\ntap ok\nwait 4000\ntap up\nwait 4000\ntap ok\nwait 4000\ntap ok\nwait 8000\n";

fn source(port: &str, signal: &str) -> String {
    let link = if port.starts_with("dp") { "dp" } else { "hdmi" };
    format!(
        r#"{{"schema":"emu.source/1","board":"dell-up2718q","devices":{{"d":{{"kind":"pc","link":"{link}"}}}},"ports":{{"{port}":"d"}},
        "signals":{{"s":{signal}}},"timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"{port}","signal":"s"}}]}}"#
    )
}

/// What one run of the page shows: the digit runs of each line with "Hz" in it or an `<n>p` name, and the picture digest.
struct Page {
    /// Per readout line, its numbers.
    lines: Vec<Vec<u32>>,
    digest: String,
}

fn numbers(text: &str) -> Vec<u32> {
    text.split(|c: char| !c.is_ascii_digit()).filter(|t| !t.is_empty()).filter_map(|t| t.parse().ok()).collect()
}

fn page(image: &[u8], src: &str, name: &str) -> Page {
    let mut m = cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let log = hook::install(&mut m, &map).unwrap();
    let f = SourceFile::parse(src).unwrap();
    let sm = embedded_map(&f.board).unwrap().unwrap();
    let json = lower_events(&f, &sm).unwrap().events_json(&sm.board);
    m.attach_events(&Schedule::parse(&json, &m.board().id, &m.board().events).unwrap()).unwrap();
    let probe = Probe { ui_state: map.ui_state, page_var: map.page_var, focus_word: map.focus_word, names: vec![] };
    let mut d = Driver::start(&mut m, probe, 500).unwrap();
    for cmd in parse(KEYS).unwrap() {
        let mut marks = Vec::new();
        d.exec(&mut m, &cmd, &mut |o| {
            if let Observed::Mark(l, r) = o {
                marks.push((l.to_owned(), r.tick, r.ui));
            }
        })
        .unwrap();
        for (label, tick, ui) in marks {
            log.push(Entry::Mark { label, tick, ui });
        }
    }
    let entries = log.entries();
    let first = entries.iter().position(|e| matches!(e, Entry::Mark { .. })).unwrap_or(0);
    let lines = entries[first..]
        .iter()
        .filter_map(|e| match e {
            Entry::Draw(d) if d.kind == 6 => d.text.as_deref(),
            _ => None,
        })
        .filter(|t| t.contains("Hz") || (t.ends_with('p') && t.len() > 3 && numbers(t).len() == 1))
        .map(numbers)
        .collect();
    let res = Resources::from_flash(image).unwrap();
    let mut r = Renderer::new(&res, 3840, 2160, 0);
    r.for_map(&map);
    r.play(&entries, &mut |_, _, _| {});
    let dir = emu_testkit::repo_root().join(".mstarfw/source_display_info");
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join(format!("{name}.png")), dump::canvas_png(&r.canvas, None)).unwrap();
    Page { lines, digest: dump::digest(&r.canvas) }
}

#[test]
#[ignore = "boots the Dell stock dump, one run per source (about 5 s each)"]
fn display_info_reflects_resolution_refresh_and_colour_family_but_not_depth_hdr_or_freesync() {
    let Some(p) = emu_testkit::repo_file("firmware-library/UP2718Q-full-1.bin") else { return };
    let image = emu_core::dump::read_holed(&p).unwrap();
    let cases: [(&str, &str, &str); 11] = [
        ("hdmi_1080p60", "hdmi1", r#"{"timing":"cta:16"}"#),
        ("hdmi_1080p60_10bit", "hdmi1", r#"{"timing":"cta:16","depth":10}"#),
        ("hdmi_1080p60_freesync", "hdmi1", r#"{"timing":"cta:16","vrr":{"kind":"freesync","min_hz":48,"max_hz":144}}"#),
        ("hdmi_1080p60_ycbcr444", "hdmi1", r#"{"timing":"cta:16","format":"ycbcr444"}"#),
        ("hdmi_4k60", "hdmi1", r#"{"timing":"cta:97"}"#),
        ("hdmi_4k60_420", "hdmi1", r#"{"timing":"cta:97","format":"ycbcr420"}"#),
        ("hdmi_4k30", "hdmi1", r#"{"timing":"cta:95"}"#),
        ("hdmi_4k30_hdr10", "hdmi1", r#"{"timing":"cta:95","hdr":"hdr10","colorimetry":"bt2020"}"#),
        ("hdmi2_1080p60", "hdmi2", r#"{"timing":"cta:16"}"#),
        ("dp_4k60", "dp1", r#"{"timing":"cta:97"}"#),
        ("dp_1080p60", "dp1", r#"{"timing":"cta:16"}"#),
    ];
    let pages: BTreeMap<&str, Page> =
        cases.iter().map(|(n, port, sig)| (*n, page(&image, &source(port, sig), n))).collect();
    let digest = |n: &str| pages[n].digest.as_str();
    // Resolution and refresh follow an HDMI source; the maximum line (3840 x 2160, 60) is the model's and stays.
    assert_eq!(pages["hdmi_1080p60"].lines, [vec![1920, 1080, 60], vec![3840, 2160, 60]]);
    assert_eq!(pages["hdmi_4k30"].lines, [vec![3840, 2160, 30], vec![3840, 2160, 60]]);
    assert_eq!(pages["hdmi2_1080p60"].lines, pages["hdmi_1080p60"].lines);
    assert_ne!(digest("hdmi2_1080p60"), digest("hdmi_1080p60"), "the input name changes");
    // At the maximum mode itself the maximum line is not drawn.
    assert_eq!(pages["hdmi_4k60"].lines, [vec![3840, 2160, 60]]);
    // A YCbCr source (the AVI Y field) changes the current line to the name form, whatever the subsampling.
    assert_eq!(pages["hdmi_1080p60_ycbcr444"].lines[0], [1080]);
    assert_eq!(pages["hdmi_4k60_420"].lines, [vec![2160]]);
    assert_ne!(digest("hdmi_1080p60_ycbcr444"), digest("hdmi_1080p60"));
    // Not reflected: colour depth, FreeSync, HDR.
    assert_eq!(digest("hdmi_1080p60_10bit"), digest("hdmi_1080p60"));
    assert_eq!(digest("hdmi_1080p60_freesync"), digest("hdmi_1080p60"));
    assert_eq!(digest("hdmi_4k30_hdr10"), digest("hdmi_4k30"));
    // A DisplayPort source: the page reads the same capture registers, and at 4K60 the maximum line is not drawn either.
    assert_eq!(pages["dp_4k60"].lines, [vec![3840, 2160, 60]]);
    assert_eq!(pages["dp_1080p60"].lines, [vec![1920, 1080, 60], vec![3840, 2160, 60]]);
}

/// Every timing of the tables and every other preset of the window's source menu on dp1: the current line carries the
/// source's size and nominal refresh.
#[test]
#[ignore = "boots the Dell stock dump, one run per source (about 5 s each)"]
fn display_info_shows_the_refresh_of_every_dp_timing_and_preset() {
    let Some(p) = emu_testkit::repo_file("firmware-library/UP2718Q-full-1.bin") else { return };
    let image = emu_core::dump::read_holed(&p).unwrap();
    let cases: [(&str, &str, &[u32]); 18] = [
        ("cta1", r#""cta:1""#, &[640, 480, 60]),
        ("cta4", r#""cta:4""#, &[1280, 720, 60]),
        ("cta31", r#""cta:31""#, &[1920, 1080, 50]),
        ("cta32", r#""cta:32""#, &[1920, 1080, 24]),
        ("cta93", r#""cta:93""#, &[3840, 2160, 24]),
        ("cta94", r#""cta:94""#, &[3840, 2160, 25]),
        ("cta95", r#""cta:95""#, &[3840, 2160, 30]),
        ("cta96", r#""cta:96""#, &[3840, 2160, 50]),
        ("dmt04", r#""dmt:0x04""#, &[640, 480, 60]),
        ("dmt09", r#""dmt:0x09""#, &[800, 600, 60]),
        ("dmt10", r#""dmt:0x10""#, &[1024, 768, 60]),
        ("dmt23", r#""dmt:0x23""#, &[1280, 1024, 60]),
        ("dmt52", r#""dmt:0x52""#, &[1920, 1080, 60]),
        ("dmt55", r#""dmt:0x55""#, &[1280, 720, 60]),
        ("hdr10", r#""cta:97","hdr":"hdr10","colorimetry":"bt2020""#, &[3840, 2160, 60]),
        ("hlg", r#""cta:97","hdr":"hlg","colorimetry":"bt2020""#, &[3840, 2160, 60]),
        ("444", r#""cta:16","format":"ycbcr444""#, &[1080]),
        // YCbCr sources show the name form, as on HDMI.
        ("420", r#""cta:97","format":"ycbcr420""#, &[2160]),
    ];
    let mut wrong = Vec::new();
    for (name, timing, want) in cases {
        let signal = format!(r#"{{"timing":{timing}}}"#);
        let lines = page(&image, &source("dp1", &signal), &format!("dp_all_{name}")).lines;
        eprintln!("{name}: {lines:?}");
        if lines.first().map(Vec::as_slice) != Some(want) {
            wrong.push((name, lines));
        }
    }
    assert!(wrong.is_empty(), "{wrong:?}");
}
