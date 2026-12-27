//! The Source menu without a machine: what is greyed, what a verb lowers to, that every schedule passes
//! the refused-span guard, the note kept in checkpoints, and opened files. No firmware needed.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::embedded;
use emu_machine::events::{Schedule, check_lowered_schedule};
use emu_window::command::Command;
use emu_window::menu::{MenuState, MenuTree, command};
use emu_window::source_menu::SourceMenu;
use emu_window::source_panel::{PRESETS, Panel, Signal, Verb};

const DELL: &str = "dell-up2718q";

fn checked(board: &str, schedule: &str) -> Schedule {
    let b = embedded(board).unwrap();
    let s = Schedule::parse(schedule, &b.id, &b.events).unwrap();
    check_lowered_schedule(&b.id, &s).unwrap();
    s
}

fn events(s: &Schedule) -> Vec<&str> {
    s.entries().iter().map(|e| e.event.as_str()).collect()
}

fn preset(id: &str) -> Verb {
    Verb::Preset(id.to_owned())
}

/// The Dell as the window starts it: dp1 plugged with the stock 4K60 event.
fn started() -> Panel {
    let mut p = Panel::new(DELL);
    p.direct("source_plug_dp1");
    p
}

fn menu_of(panel: &Panel) -> MenuTree {
    let sources = SourceMenu::of(panel, &[], 0, false);
    MenuTree::build(&MenuState { sources, ..MenuState::default() })
}

#[test]
fn the_start_state_is_dp1_4k60_and_the_status_line_says_so() {
    let p = started();
    assert_eq!(p.line(0).unwrap(), "SRC DP1 4K60");
    assert_eq!(p.ports(0)["dp1"].signal, Signal::Preset("4k60".into()));
}

#[test]
fn every_preset_on_every_located_dell_port_lowers_and_passes_the_guard() {
    for port in ["dp1", "hdmi1", "hdmi2"] {
        for (id, _) in PRESETS {
            let mut p = started();
            let l = p.apply(port, &preset(id), 0).unwrap_or_else(|e| panic!("{port} {id}: {e}"));
            checked(DELL, &l.schedule);
            assert_eq!(p.ports(0)[port].signal, Signal::Preset(id.into()), "{port} {id}");
        }
    }
}

#[test]
fn blank_hotplug_and_unplug_post_the_board_events() {
    let mut p = started();
    let l = p.apply("dp1", &Verb::Blank, 0).unwrap();
    assert_eq!(events(&checked(DELL, &l.schedule)), ["source_plug_dp1", "lane_lock_lost_dp1"]);
    assert_eq!(p.line(0).unwrap(), "SRC DP1 4K60 BLANKED");
    let l = p.apply("dp1", &Verb::Plug, 0).unwrap();
    let want = ["source_plug_dp1", "lane_lock_lost_dp1", "lane_lock_regained_dp1"];
    assert_eq!(events(&checked(DELL, &l.schedule)), want);
    let l = p.apply("dp1", &Verb::Hotplug, 0).unwrap();
    let s = checked(DELL, &l.schedule);
    // a schedule lists tick entries first: the plug after the gap, then what happens at once (instruction count 0)
    assert_eq!(events(&s), ["source_plug_dp1", "source_plug_dp1", "source_unplug_dp1"]);
    let at: Vec<u64> = s.entries().iter().map(|e| e.at).collect();
    assert_eq!(at, [emu_window::source_panel::HOTPLUG_GAP, 0, 0]);
    let l = p.apply("dp1", &Verb::Unplug, 0).unwrap();
    assert_eq!(events(&checked(DELL, &l.schedule)), ["source_plug_dp1", "source_unplug_dp1"]);
    assert_eq!(p.line(0).unwrap(), "SRC NONE");
    let l = p.apply("dp1", &Verb::Plug, 0).unwrap();
    checked(DELL, &l.schedule);
    assert_eq!(p.line(0).unwrap(), "SRC DP1 4K60", "plug brings the last signal back");
}

#[test]
fn a_port_greys_what_it_cannot_do_and_names_its_status() {
    let p = started();
    assert_eq!(p.refusal("dp0", &Verb::Plug, 0), None);
    assert!(p.refusal("hdmi1", &Verb::Blank, 0).unwrap().contains("no lock events"));
    assert!(p.refusal("hdmi1", &Verb::Unplug, 0).is_some());
    assert!(p.refusal("dp1", &Verb::Plug, 0).is_some());
    let tree = menu_of(&p);
    let enabled = |id: &str| tree.find(id).map(|i| i.enabled);
    assert_eq!(enabled("src:dp1:blank"), Some(true));
    assert_eq!(enabled("src:dp1:plug"), Some(false));
    assert_eq!(enabled("src:hdmi1:blank"), Some(false));
    assert_eq!(enabled("src:hdmi1:preset=4k60-hdr10"), Some(true));
    assert_eq!(tree.find("src:dp1:preset=4k60").unwrap().checked, Some(true));
    let menu = tree.menus.iter().find(|m| m.title == "Source").unwrap();
    let labels: Vec<&str> = menu.items.iter().map(|i| i.label.as_str()).collect();
    assert!(labels.contains(&"DP0 (located)"), "{labels:?}");
    assert!(labels.contains(&"HDMI1 (located)"), "{labels:?}");
}

#[test]
fn a_sibling_offers_dp_and_hdmi_formats_and_a_board_without_a_map_says_so() {
    let mut p = Panel::new("ktc-m27p20p");
    p.direct("source_plug_dp1");
    assert!(p.refusal("dp1", &preset("1080p60"), 0).is_none());
    assert!(p.refusal("hdmi1", &preset("1080p60"), 0).is_none());
    assert!(p.refusal("dp1", &Verb::Unplug, 0).is_none());
    checked("ktc-m27p20p", &p.apply("dp1", &Verb::Unplug, 0).unwrap().schedule);
    let none = Panel::new("dell-up3218k");
    assert_eq!(none.line(0), None);
    let tree = menu_of(&none);
    let menu = tree.menus.iter().find(|m| m.title == "Source").unwrap();
    assert_eq!(menu.items.len(), 1);
    assert!(menu.items[0].label.contains("no source map") && !menu.items[0].enabled);
}

#[test]
fn item_ids_become_commands() {
    assert_eq!(command("src:hdmi2:hotplug"), Some(Command::Source { port: "hdmi2".into(), verb: Verb::Hotplug }));
    assert_eq!(
        command("src:dp1:preset=4k60-hlg"),
        Some(Command::Source { port: "dp1".into(), verb: preset("4k60-hlg") })
    );
    assert_eq!(command("srcfile:/a/b.json"), Some(Command::OpenSource("/a/b.json".into())));
    assert_eq!(command("src:dp1:nonsense"), None);
}

const FILE: &str = r#"{"schema":"emu.source/1","board":"dell-up2718q",
 "devices":{"pc":{"kind":"pc","link":"hdmi"}},"ports":{"hdmi1":"pc"},
 "signals":{"movie":{"timing":"cta:95","hdr":"hdr10","colorimetry":"bt2020"}},
 "timeline":[{"at":{"ticks":0},"do":"plug","port":"hdmi1","signal":"movie"},
             {"at":{"ticks":5000},"do":"unplug","port":"hdmi1"}]}"#;

#[test]
fn an_opened_file_drives_the_status_line_until_a_verb_takes_over() {
    let mut p = started();
    let l = p.open(FILE, 100).unwrap();
    checked(DELL, &l.schedule);
    assert_eq!(p.line(100).unwrap(), "SRC HDMI1 MOVIE");
    assert_eq!(p.line(5200).unwrap(), "SRC NONE");
    let note = p.note();
    let mut again = Panel::new(DELL);
    again.restore(&note);
    assert_eq!(again.line(200).unwrap(), "SRC HDMI1 MOVIE", "the note carries the file");
    // a verb keeps the file's signal on the other port
    let l = p.apply("dp1", &preset("1080p60"), 200).unwrap();
    checked(DELL, &l.schedule);
    assert_eq!(p.line(9000).unwrap(), "SRC DP1 1080P60, HDMI1 MOVIE");
}

#[test]
fn files_the_window_cannot_serve_are_refused() {
    let mut p = started();
    let other = FILE.replace("dell-up2718q", "ktc-m27p20p");
    assert!(p.open(&other, 0).unwrap_err().contains("the file is for"));
    let host = FILE.replace(r#""do":"unplug","port":"hdmi1""#, r#""do":"host_read","port":"hdmi1","what":"edid""#);
    assert!(p.open(&host, 0).is_err());
    assert_eq!(p.line(0).unwrap(), "SRC DP1 4K60", "a refused file changes nothing");
}

#[test]
fn a_note_round_trips_a_blanked_preset() {
    let mut p = started();
    p.apply("dp1", &Verb::Blank, 0).unwrap();
    let mut q = Panel::new(DELL);
    q.restore(&p.note());
    assert_eq!(q.ports(0), p.ports(0));
}

#[test]
fn a_direct_plug_carries_computed_rows_only_where_the_map_says_so() {
    assert!(Panel::new("dell-up2718q").direct_plug("source_plug_dp1", 0).is_none());
    for board in ["ktc-m27p20p", "cooler-master-gp27u"] {
        let mut p = Panel::new(board);
        p.apply("hdmi1", &preset("4k60"), 0).unwrap();
        assert!(p.direct_plug("source_unplug_dp1", 0).is_none());
        let schedule = p.direct_plug("source_plug_dp1", 0).unwrap().unwrap().schedule;
        checked(board, &schedule);
        // capture h period of 4K60: 0x82c7 (the fixed rows have 0x8200, which reads as 83 Hz)
        let v: serde_json::Value = serde_json::from_str(&schedule).unwrap();
        let rows = v["events"][0]["rows"].as_array().unwrap();
        assert!(rows.contains(&serde_json::json!([0xA026_0880_u32, 0xC7])), "{rows:?}");
        assert_eq!(p.ports(0).keys().collect::<Vec<_>>(), ["dp1"]);
    }
}
