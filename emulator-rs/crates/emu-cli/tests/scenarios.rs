//! Ignored tier: every scenario file under `emulator-rs/data/scenarios/` through `emu test` on the Dell stock dump
//! (`firmware-library/UP2718Q-full-1.bin`; skips with a message when it is absent), one test per file. The other
//! files are run by `sweep_scenarios.rs` and `walk_scenarios.rs`, which assert the same and more.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod scenario_run;

fn check(file: &str) {
    let Some((code, report)) = scenario_run::run("scenario-test", file) else { return };
    let s = &report["scenarios"][0];
    let status = s["status"].as_str().unwrap();
    assert!(status == "pass", "{} is {status}: {s}", s["file"]);
    assert_eq!(code, Some(0), "{}", report["summary"]);
}

macro_rules! scenarios {
    ($($name:ident),+ $(,)?) => {
        const FILES: &[&str] = &[$(stringify!($name)),+];
        $(
            #[test]
            #[ignore = "boots the Dell stock dump and replays one scenario file; needs the local dump"]
            fn $name() {
                check(stringify!($name));
            }
        )+
    };
}

scenarios!(
    dell_ddc_basic,
    dell_ddc_map,
    dell_ddc_receiver,
    dell_delivery_compare,
    dell_factory_burnin,
    dell_factory_burnin_resume,
    dell_factory_button_test,
    dell_factory_entry_ddc,
    dell_factory_entry_keys,
    dell_factory_holds,
    dell_factory_menu,
    dell_factory_menu_modes,
    dell_factory_menu_values,
    dell_factory_patterns,
    dell_factory_reset_bid,
    dell_factory_selftest,
    dell_halt_input_select,
    dell_halt_pbp_swap,
    dell_keymap_walk,
    dell_nine_walk,
    dell_adaptive,
    dell_colour,
    dell_hdr_uniformity,
    dell_lang_ja_rows,
    dell_lcd,
    dell_bc,
    dell_color,
    dell_display,
    dell_hdr_rows,
    dell_input,
    dell_menu,
    dell_movie_game,
    dell_others,
    dell_pbp_on,
    dell_personalize,
    dell_pip,
    dell_shortcuts,
    dell_usb,
    dell_pippbp_modes,
    dell_pippbp_pbp,
    dell_pippbp_pip_large,
    dell_pippbp_pip_small,
    dell_settings_profiles,
    dell_hdr_source,
    dell_hdmi_freesync,
    dell_dp0,
    dell_mdp_alone,
    dell_mdp_switch,
    dell_mdp_pbp,
    dell_mdp_tile,
    up3218k_preset_modes,
);

#[test]
fn every_scenario_file_has_exactly_one_test() {
    let mut there: Vec<String> = std::fs::read_dir(scenario_run::dir())
        .unwrap()
        .map(|e| e.unwrap().path())
        .filter(|p| p.extension().is_some_and(|e| e == "jsonl"))
        .map(|p| p.file_stem().unwrap().to_str().unwrap().to_owned())
        .collect();
    there.sort();
    let mut tested: Vec<String> = FILES.iter().map(|f| (*f).to_owned()).collect();
    for (other, prefix) in [(include_str!("sweep_scenarios.rs"), "dell_"), (include_str!("walk_scenarios.rs"), "dell_")]
    {
        tested.extend(other.lines().filter_map(|l| {
            let l = l.trim().strip_prefix("replay!(")?;
            Some(format!("{prefix}{}", l.split([',', ')']).next()?))
        }));
    }
    tested.sort();
    assert_eq!(there, tested);
}
