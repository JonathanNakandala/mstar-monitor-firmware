//! The Dough Spectrum One's GPIO button (`key_press_code_fe`) sends the firmware into standby. The way there stores to
//! interrupt-mask and standby-domain registers the board's table has to list; the routine ends in a jump to itself.
//!
//! Needs the firmware library (git-ignored) and skips without it.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::Session;
use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use serde_json::json;

#[test]
fn the_gpio_button_runs_into_standby_with_every_register_known() {
    // (file, the routine's last instruction: `j` to itself)
    for (name, halt) in [("es07d03-107", 0x0020_e526u32), ("es07d02-101", 0x0020_e5b5)] {
        let file = format!("firmware-library/mstar/mst9u4/dough-spectrum-one/dough-spectrum-one_{name}_update-image_");
        let Some(dir) = emu_testkit::repo_file("firmware-library/mstar/mst9u4/dough-spectrum-one") else {
            eprintln!("skip: no Dough images");
            return;
        };
        let found = std::fs::read_dir(dir).unwrap().flatten().map(|e| e.path()).find(|p| {
            p.to_str().is_some_and(|p| {
                let tail = &file["firmware-library/".len()..];
                p.contains(tail) && std::path::Path::new(p).extension().is_some_and(|x| x == "bin")
            })
        });
        let Some(path) = found else {
            eprintln!("skip: no image {name}");
            continue;
        };
        let image = emu_core::dump::read(path).unwrap();
        let mut m = cache::booted(&image, "dough-spectrum-one", &BootTarget::MAIN_LOOP).unwrap();
        let list = [(9000, "key_press_code_fe"), (9500, "key_release_all")];
        let entries: Vec<_> = list.iter().map(|(t, e)| json!({"at": {"ticks": t}, "event": e})).collect();
        let text = json!({"schema": "emu.events/1", "events": entries}).to_string();
        m.attach_events(&Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()).unwrap();
        let mut s = Session::attach(&mut m, false).unwrap();
        // Short of the routine an unknown register would end the run with an error.
        for _ in 0..200 {
            if let Err(e) = s.run(&mut m, 100) {
                let e = e.to_string();
                assert!(e.contains("stuck") && e.contains(&format!("{halt:#x}")), "{name}: {e}");
                break;
            }
        }
        assert_eq!(m.cpu.pc, halt, "{name}: the standby routine was reached");
    }
}
