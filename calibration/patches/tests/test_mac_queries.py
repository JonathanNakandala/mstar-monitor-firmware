"""link_info.py and mac_state.py: dry unless asked, and what they make of the system's answers."""

import json

import link_info
import mac_state


def test_both_are_dry_without_execute(monkeypatch, capsys):
    def refuse(*args, **options):
        raise AssertionError("a dry run started a process")

    monkeypatch.setattr(link_info.subprocess, "run", refuse)
    assert link_info.main([]) == 0
    assert mac_state.main([]) == 0
    assert capsys.readouterr().out.count("DRY RUN") == 2


def test_mode_and_link_lines_are_found():
    profiler = json.dumps({"SPDisplaysDataType": [{"spdisplays_ndrvs": [
        {"_name": "SCREEN", "_spdisplays_resolution": "1920 x 1080 @ 60.00Hz", "_spdisplays_pixels": "3840 x 2160"}]}]})
    assert link_info.parse_system_profiler(profiler) == [{"name": "SCREEN", "resolution": "3840x2160", "refresh_hz": 60.0}]
    assert link_info.parse_ioreg('  "PixelEncoding" = 0\n  "Other" = 1\n') == ['"PixelEncoding" = 0']


def test_what_is_not_ready_is_named():
    display = {"built_in": False, "true_tone_enabled": True, "night_shift_factor": 0.4}
    notes = {key: wanted or "x" for key, wanted in mac_state.WANTED_NOTES.items()}
    out = mac_state.problems({"corebrightness": {"displays": {"0123456789": display}}, "notes": notes})
    assert len(out) == 2 and "True Tone" in out[0] and "Night Shift" in out[1]
