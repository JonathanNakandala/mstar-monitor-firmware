"""Calibrate a slot, save it, and put the old one back.

Everything up to the save changes the monitor's working memory only. The save is a separate, explicit choice, needs an
EEPROM backup, a passing check and a typed sentence, and is read back from the settings memory afterwards.
"""

import json

import numpy as np

from . import encode as enc
from . import fit, score, slots
from .checks import Clipped, check_levels, measure_with_drift
from .monitor import Monitor, Refused
from .slots import SlotBackup
from .targets import Target

# 75 is a gain of exactly 1; more only amplifies and clips, so the search goes down. The ordinary contrast code (VCP 12) is
# not used: with uniformity on it says 75 whatever the slot holds.
CONTRASTS = (75, 73, 71)
HEADROOM = 1.06  # the white point correction takes a few per cent of the light


def confirm(ask, phrase: str, what: str) -> None:
    if ask(f"{what}\nType {phrase} to continue: ").strip() != phrase:
        raise Refused("not confirmed")


# -- writing and checking -----------------------------------------------------------------------

def send_settings(monitor: Monitor, settings: fit.Settings, only=None) -> dict:
    """Write stages to the working copy and the picture; return what was written."""
    written = {}
    for name, codes in settings.codes().items():
        if only is None or name in only:
            monitor.write_table(enc.TABLES[name], codes)
            written[name] = codes
    if only is None or "matrix" in only:
        monitor.write_matrix(settings.matrix)
        written["matrix"] = np.array(enc.matrix_codes(settings.matrix), dtype=np.int16)
    return written


def write_stage(monitor: Monitor, name: str, value) -> None:
    """One stage (table, matrix or level) to the working copy and the picture."""
    if name in enc.TABLES:
        monitor.write_table(enc.TABLES[name], value)
    elif name == "matrix":
        monitor.write_matrix(np.asarray(value).reshape(3, 3) / enc.MATRIX_ONE)
    else:
        monitor.write_level(enc.SUB_BRIGHTNESS if name == "brightness" else enc.SUB_CONTRAST, int(value))


def read_back(monitor: Monitor, written: dict) -> None:
    for name, value in written.items():
        if name in enc.TABLES:
            got = monitor.read_table(enc.TABLES[name])
        elif name == "matrix":
            got = np.array(monitor.read_matrix(), dtype=np.int16)
        else:
            got = np.array(monitor.read_level(enc.SUB_BRIGHTNESS if name == "brightness" else enc.SUB_CONTRAST))
        if not np.array_equal(got, value):
            raise Refused(f"read-back of {name} does not match what was written")


def save_and_check(monitor: Monitor, slot: int, written: dict, ask) -> None:
    """The one place that saves. The save goes to whichever CAL preset is selected, so that is asked before and after the
    confirmation."""
    monitor.require_slot(slot)
    read_back(monitor, written)
    confirm(ask, f"SAVE CAL{slot}", f"This overwrites CAL{slot} in the monitor's settings memory (EEPROM). Do not take the "
                                    "power away until this program says that it was read back.")
    monitor.require_slot(slot)
    monitor.saving_allowed = True
    try:
        monitor.save()
        monitor.saving_allowed = False
        slots.reload_slot(monitor, slot, ask)
        read_back(monitor, written)
    except (Exception, KeyboardInterrupt) as e:
        raise Refused(f"the save was sent, but CAL{slot} was not read back as written ({e or type(e).__name__}). The slot may hold "
                      "a mix of old and new. Run `restore` with your EEPROM backup") from e
    finally:
        monitor.saving_allowed = False


def check_way_back(old: SlotBackup, eeprom_record: bytes | None, accept_inexact: bool, log=print) -> None:
    """Refuse a save that could not be undone from files that are there and checked."""
    if eeprom_record is None:
        raise Refused("a save needs --eeprom-backup, a backup made with `fwtool backup eeprom`: without it the old contents of "
                      "the slot cannot be put back")
    if old.empty:
        if slots.holds_calibration(eeprom_record):
            raise Refused("the slot backup says that the slot was empty, the EEPROM backup holds a calibration in it: make both again")
        log(f"CAL{old.slot} is empty. No message can empty it again; Dell's Factory Reset does, with all your settings.")
        return
    if old.record != eeprom_record:
        raise Refused("the slot backup was not made with this EEPROM backup: run `backup` again with --eeprom-backup")
    if (off := slots.switched_off(eeprom_record)) and not accept_inexact:
        raise Refused(f"in CAL{old.slot} these stages are switched off: {', '.join(off)}. A write switches them on and no message "
                      "switches them off, so the old state could not be put back exactly (--accept-inexact-restore)")


# -- does the monitor behave as read from its program? ------------------------------------------

def probe(monitor: Monitor, meter, log=print) -> dict:
    """Working memory only. Checks the matrix's orientation and sign, and that gamma comes after the matrix."""
    base = fit.identity()
    send_settings(monitor, base)
    patches = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (64 / 255, 0, 0)], float)
    xyz = meter.measure(patches)
    black = xyz[0]
    primaries = (xyz[1:4] - black).T

    def amounts(patch):
        return np.linalg.solve(primaries, meter.measure([patch])[0] - black)

    test = fit.identity()
    test.matrix = np.array([[1, 0, 0], [0.5, 1, 0], [0, 0, 1.0]])
    send_settings(monitor, test, only={"matrix"})
    routed = amounts((1, 0, 0))
    orientation = bool(routed[1] > 0.05 and routed[2] < 0.05)

    test.matrix = np.array([[1, 0, 0], [-0.25, 1, 0], [0, 0, 1.0]])
    send_settings(monitor, test, only={"matrix"})
    both, green = amounts((1, 1, 0)), amounts((0, 1, 0))
    negative = bool(both[1] < 0.9 * green[1])

    # Gamma after the matrix: sqrt(0.25 * x). Before it: 0.25 * sqrt(x).
    test = fit.identity()
    test.matrix = np.array([[0.25, 0, 0], [0, 1, 0], [0, 0, 1.0]])
    test.gamma = np.sqrt(test.gamma)
    send_settings(monitor, test, only={"matrix", "gamma"})
    seen = meter.measure([(1, 0, 0)])[0]
    test.matrix, test.gamma = np.eye(3), base.gamma
    send_settings(monitor, test, only={"matrix", "gamma"})
    after = meter.measure([(128 / 255, 0, 0)])[0]  # drive sqrt(0.25)
    before = meter.measure([(64 / 255, 0, 0)])[0]  # drive 0.25
    order = bool(abs(seen[1] - after[1]) < abs(seen[1] - before[1]))
    send_settings(monitor, base)
    result = {"matrix_row_is_output": orientation, "negative_coefficients": negative, "gamma_after_matrix": order}
    log(f"probe: {result}")
    return result


# -- calibration --------------------------------------------------------------------------------

def find_brightness(monitor: Monitor, meter, luminance: float, log=print) -> int:
    """Lowest brightness whose white reaches the target with headroom, else 100. The menu greys brightness out on a CAL
    preset, so it is set by message, as Dell's program does. Working memory only."""
    low, high = 0, 100
    while low < high:
        middle = (low + high) // 2
        monitor.write_level(enc.SUB_BRIGHTNESS, middle)
        if monitor.read_level(enc.SUB_BRIGHTNESS) != middle:
            raise Refused("the monitor did not take the brightness value")
        white = float(meter.measure([(1, 1, 1)])[0][1])
        log(f"brightness {middle}: white {white:.1f} cd/m2")
        if white >= luminance * HEADROOM:
            high = middle
        else:
            low = middle + 1
    monitor.write_level(enc.SUB_BRIGHTNESS, low)
    return low


def set_levels(monitor: Monitor, meter, target: Target, brightness: int, set_brightness: bool, log) -> tuple[int, int, dict]:
    """(contrast, brightness, readings): the highest contrast of CONTRASTS that does not clip. The levels go in before any
    measuring, because sending them switches stages on that change the picture."""
    clipped = None
    for contrast in CONTRASTS:
        monitor.write_level(enc.SUB_CONTRAST, contrast)
        if set_brightness:
            brightness = find_brightness(monitor, meter, target.luminance, log)
        else:
            monitor.write_level(enc.SUB_BRIGHTNESS, brightness)
        log(f"checking clipping and headroom at contrast {contrast}")
        try:
            return contrast, brightness, check_levels(meter, target.luminance, brightness)
        except Clipped as e:
            # The same steps clip again: the contrast is not the cause, so stop measuring.
            if contrast == CONTRASTS[-1] or e.steps == clipped:
                raise
            clipped = e.steps
            log(f"clipped at contrast {contrast}: {e}")
    raise AssertionError("unreachable")


def calibrate(monitor: Monitor, meter, slot: int, target: Target, old: SlotBackup, ask, *, mode: str = "encoded",
              rounds: int = 2, log=print, save: bool = False, eeprom_record: bytes | None = None,
              accept_errors: bool = False, accept_partial_backup: bool = False, accept_inexact_restore: bool = False,
              strict: bool = False, set_brightness: bool = False) -> dict:
    """Measure, work out, load and check. Saves only with `save`. To undo what was not saved: select the other CAL preset and
    then this one, or switch the monitor off."""
    if old.slot != slot:
        raise Refused(f"the backup is of CAL{old.slot}")
    if save:
        check_way_back(old, eeprom_record, accept_inexact_restore, log)
    elif old.record is None and not old.empty and not accept_partial_backup:
        raise Refused("this backup has no stored record, so it does not hold the slot's switches or uniformity grid. For a preview "
                      "that is enough if you say so (--accept-partial-backup); a save needs an EEPROM backup")
    slots.reload_slot(monitor, slot, ask)
    if not old.empty and not slots.same(slots.read_sections(monitor), old.sections):
        raise Refused(f"CAL{slot} no longer reads as in the backup: make a new backup")
    confirm(ask, f"WRITE CAL{slot}",
            f"This changes the picture in CAL{slot} (working memory) and measures it. Nothing is saved yet.\nBrightness is "
            f"{monitor.read_level(enc.SUB_BRIGHTNESS)}; contrast will be set to {CONTRASTS[0]}, or lower if the top levels clip"
            + ("; brightness will be changed to reach the target." if set_brightness else "."))
    monitor.require_slot(slot)
    brightness = monitor.read_level(enc.SUB_BRIGHTNESS)
    monitor.writable = True
    try:
        probes = probe(monitor, meter, log)
        if not (probes["matrix_row_is_output"] and probes["negative_coefficients"]):
            raise Refused(f"the matrix does not behave as assumed: {probes}")
        if mode == "encoded" and not probes["gamma_after_matrix"]:
            raise Refused("gamma is not after the matrix: use --mode linear")
        contrast, brightness, levels = set_levels(monitor, meter, target, brightness, set_brightness, log)
        drifts = []

        def measure(patches):
            xyz, drift = measure_with_drift(meter, patches)
            drifts.append(drift)
            return xyz

        log("measuring the panel")
        patches = fit.characterisation_patches()
        panel = fit.fit_panel(patches, measure(patches))
        solution = fit.solve(panel, target, mode)
        for note in solution.notes:
            log(note)
        if solution.luminance < target.luminance * 0.995:
            raise Refused(f"after correcting the white point only {solution.luminance:.0f} cd/m2 is reachable, not "
                          f"{target.luminance:.0f} (brightness {brightness}): ask for less with --luminance")
        written = send_settings(monitor, solution.settings)
        greys = fit.neutral_patches()
        for number in range(rounds):
            log(f"grey correction {number + 1} of {rounds}")
            solution = fit.refine(solution, panel, target, greys, measure(greys))
            written.update(send_settings(monitor, solution.settings, only={"final"}))
        for name, value in (("brightness", brightness), ("contrast", contrast)):
            write_stage(monitor, name, value)
            written[name] = np.array(value)
        read_back(monitor, written)

        checks = score.verification_patches()
        result = score.report(checks, measure(checks), target, solution.luminance, panel)
        result.update(contrast_setting=contrast, brightness_setting=brightness, probes=probes, mode=mode,
                      luminance=solution.luminance, saved=False, strict=strict, levels=levels, drift=drifts,
                      within_limits=score.acceptable(result, strict))
        log(json.dumps(result, indent=2))
        if not save:
            return result
        if not result["within_limits"] and not accept_errors:
            raise Refused("the errors in the check are too large; nothing saved (--accept-errors overrides)")
        save_and_check(monitor, slot, written, ask)
        result["saved"] = True
        log("saved, and read back from the settings memory")
        return result
    finally:
        monitor.writable = monitor.saving_allowed = False
        if not monitor.save_sent:  # if it was, the messages of save_and_check say how it stands
            log(f"Nothing was saved. The preview goes when you select CAL{3 - slot} and then CAL{slot} (in the menu, or with "
                "`discard`), or switch the monitor off.")


def restore(monitor: Monitor, slot: int, record: bytes, ask, log=print) -> None:
    """The stored record of an EEPROM backup back into the slot: load it, save it, read it back."""
    plan = slots.restore_plan(record)
    if off := slots.switched_off(record):
        log(f"Not exact: switched off in the old slot, and on in the slot if a calibration was saved there since: {', '.join(off)}. "
            "Tables and the matrix are written as pass-through; brightness and contrast keep what the slot holds now.")
    slots.reload_slot(monitor, slot, ask)
    confirm(ask, f"WRITE CAL{slot}", f"This loads the old calibration into CAL{slot} (working memory).")
    monitor.require_slot(slot)
    monitor.writable = True
    try:
        for name, value in plan.items():
            write_stage(monitor, name, value)
        read_back(monitor, plan)
        save_and_check(monitor, slot, plan, ask)
    finally:
        monitor.writable = monitor.saving_allowed = False
