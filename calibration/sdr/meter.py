"""Showing patches and reading them, in two ways with the same `measure(patches)`.

`MetalMeter` (10-bit, a Mac): `calibration/patches/patch.swift` draws on a 10-bit surface without a colour space and makes the
video card's curves straight; ArgyllCMS's `spotread` reads. `ArgyllMeter` (8-bit, the fallback): `dispread` draws and reads.
A 10-bit surface does not show that 10 bits reach the panel; `step_test` looks at that. Neither controls True Tone, Night
Shift, dithering or the output format.
"""

import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import measure
import numpy as np

LUT_TOLERANCE = 0.002  # departure from a straight video LUT that stops a measurement


class MeterError(Exception):
    pass


def ti1_text(patches: np.ndarray) -> str:
    rows = [f"{i} " + " ".join(f"{v * 100:.5f}" for v in p) + " 0.0 0.0 0.0"
            for i, p in enumerate(patches, 1)]
    return "\n".join([
        "CTI1", "", 'DESCRIPTOR "SDR patches"', 'ORIGINATOR "sdr"', 'COLOR_REP "RGB"',
        "", "NUMBER_OF_FIELDS 7", "BEGIN_DATA_FORMAT",
        "SAMPLE_ID RGB_R RGB_G RGB_B XYZ_X XYZ_Y XYZ_Z", "END_DATA_FORMAT", "",
        f"NUMBER_OF_SETS {len(rows)}", "BEGIN_DATA", *rows, "END_DATA", ""])


def linear_cal_text() -> str:
    rows = [f"{i / 255:.8f} " * 4 for i in range(256)]
    return "\n".join([
        "CAL", "", 'DESCRIPTOR "linear"', 'ORIGINATOR "sdr"', 'DEVICE_CLASS "DISPLAY"',
        'COLOR_REP "RGB"', "", "NUMBER_OF_FIELDS 4", "BEGIN_DATA_FORMAT",
        "RGB_I RGB_R RGB_G RGB_B", "END_DATA_FORMAT", "", "NUMBER_OF_SETS 256", "BEGIN_DATA",
        *rows, "END_DATA", ""])


def parse_ti3(text: str, patches: np.ndarray) -> np.ndarray:
    """Absolute XYZ in the order of `patches`, matched and checked by RGB value."""
    lines = text.splitlines()
    keywords = {}
    for line in lines:
        parts = line.split(None, 1)
        if len(parts) == 2:
            keywords.setdefault(parts[0], parts[1].strip().strip('"'))
    try:
        fields = lines[lines.index("BEGIN_DATA_FORMAT") + 1].split()
        data = [line.split() for line in
                lines[lines.index("BEGIN_DATA") + 1 : lines.index("END_DATA")]]
        column = {name: i for i, name in enumerate(fields)}
        rgb = np.array([[float(r[column[f"RGB_{c}"]]) for c in "RGB"] for r in data]) / 100
        xyz = np.array([[float(r[column[f"XYZ_{c}"]]) for c in "XYZ"] for r in data])
    except (ValueError, KeyError, IndexError) as e:
        raise MeterError(f"cannot read the .ti3 file: {e}") from e
    if len(rgb) != len(patches) or not np.allclose(rgb, patches, atol=1e-4):
        raise MeterError("measured patches do not match the requested ones")
    if keywords.get("NORMALIZED_TO_Y_100", "NO") == "YES":
        try:
            white_y = float(keywords["LUMINANCE_XYZ_CDM2"].split()[1])
        except (KeyError, IndexError, ValueError) as e:
            raise MeterError("normalised readings without a white luminance") from e
        xyz = xyz * white_y / 100
    return xyz


class MetalMeter:
    """10-bit SDR patches from patch.swift, read one at a time with spotread."""

    def __init__(self, ccss: Path | None, window: float = 10, settle: float = 1.0,
                 patch_factory=None, reader_factory=None, sleep=time.sleep):
        self.ccss, self.window, self.settle, self.sleep = ccss, window, settle, sleep
        self.patch_factory = patch_factory or (lambda: measure.Patches("sdr10"))
        self.reader_factory = reader_factory or (lambda: measure.Spotread(self.ccss))
        self.patches = self.reader = self.awake = None

    def _open(self) -> None:
        if self.patches is None:
            self.patches = self.patch_factory()
        if self.reader is None:
            self.reader = self.reader_factory()
            self.awake = subprocess.Popen(["caffeinate", "-d"]) if sys.platform == "darwin" else None

    def _check(self, reply: str) -> None:
        info = dict(kv.split("=") for kv in reply.split()[1:])
        if info.get("rect") == "0x0":
            raise MeterError("the patch blanked while it was being read")
        deviation = float(info.get("lut", -1))
        if not 0 <= deviation <= LUT_TOLERANCE:
            raise MeterError(f"the video LUT is not linear or cannot be read ({deviation}): turn "
                             "off anything that changes it, or use --patches 8bit")

    def measure(self, patches) -> np.ndarray:
        out = []
        try:
            self._open()
            for rgb in np.asarray(patches, dtype=float):
                values = " ".join(f"{v:.8f}" for v in rgb)
                self.patches.send(f"show {values} {self.window}")
                self.sleep(self.settle)
                self.patches.send("info")  # restarts the 20 s blanking timer
                out.append(self.reader.read()[:3])
                self._check(self.patches.send("info"))
            self.patches.send("black")
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            raise MeterError(str(e)) from e
        return np.maximum(np.array(out, dtype=float), 0)

    def close(self) -> None:
        for part in (self.patches, self.reader):
            if part is not None:
                part.close()
        if self.awake is not None:
            self.awake.terminate()
        self.patches = self.reader = self.awake = None


# -- does the patch path carry more than 8 bits? ------------------------------------------------

STEP_BASES = (256, 512)  # 10-bit codes: dim enough for large relative steps, bright enough to read
STEP_SPAN = 9  # consecutive 10-bit codes, covering two 8-bit steps
STEP_PASSES = 4


def step_verdict(codes, readings) -> dict:
    """`readings`: (passes, codes) luminance. Which explains it: every 10-bit code distinct, or
    only the 8-bit codes they round or truncate to?"""
    codes, readings = np.asarray(codes), np.asarray(readings, dtype=float)
    mean = readings.mean(axis=0)
    resid = readings - readings.mean(axis=1, keepdims=True)
    sem = float(np.sqrt(resid.var(axis=0, ddof=1).mean() / len(readings)))
    sem = max(sem, 1e-4 * float(mean.mean()), 1e-6)
    models = {"10-bit": [codes / 1023],
              "8-bit": [np.rint(codes * 255 / 1023) / 255, np.floor(codes * 255 / 1023) / 255,
                        (codes // 4) / 255]}
    chi2, rise = {}, 0.0
    for name, variants in models.items():
        chi2[name] = np.inf
        for drive in variants:
            design = np.stack([np.ones_like(mean), drive**2.2], axis=1)
            (offset, slope), *_ = np.linalg.lstsq(design, mean, rcond=None)
            if slope > 0:
                residual = (mean - design @ (offset, slope)) / sem
                chi2[name] = min(chi2[name], float(residual @ residual))
        rise = float(mean[-1] - mean[0])
    verdict = "inconclusive"
    if rise > 8 * sem:
        for name, other in (("10-bit", "8-bit"), ("8-bit", "10-bit")):
            if chi2[name] < chi2[other] / 4 and chi2[name] / (len(codes) - 2) < 4:
                verdict = name
    return {"verdict": verdict, "noise_cdm2": sem, "rise_cdm2": rise,
            "misfit_10bit": chi2["10-bit"], "misfit_8bit": chi2["8-bit"],
            "steps_cdm2": [round(float(v), 4) for v in np.diff(mean)]}


def step_test(meter, bases=STEP_BASES, passes: int = STEP_PASSES) -> dict:
    """Grey steps of one 10-bit code. Passes alternate direction, so steady drift cancels."""
    results = {}
    for base in bases:
        codes = np.arange(base, base + STEP_SPAN)
        order = np.concatenate([codes if i % 2 == 0 else codes[::-1] for i in range(passes)])
        xyz = meter.measure(np.repeat((order / 1023)[:, None], 3, axis=1))
        rows = xyz[:, 1].reshape(passes, STEP_SPAN)
        rows[1::2] = rows[1::2, ::-1].copy()
        results[base] = step_verdict(codes, rows)
    seen = {r["verdict"] for r in results.values()}
    seen.discard("inconclusive")
    return {"verdict": seen.pop() if len(seen) == 1 else "inconclusive", "bases": results}


def monitor_number(argyll_bin: Path, run=subprocess.run) -> int:
    """Argyll's number for the Dell. Never a guess: its default is the computer's own screen."""
    usage = run([str(argyll_bin / "dispread")], capture_output=True, text=True)
    found = re.findall(r"^ +(\d+) = '[^'\n]*UP2718Q", usage.stdout + usage.stderr, re.M)
    if len(found) != 1:
        raise MeterError("cannot tell which of Argyll's displays is the UP2718Q: give --display N")
    return int(found[0])


class ArgyllMeter:
    def __init__(self, argyll_bin: Path, ccss: Path | None, display: int = 1,
                 workdir: Path | None = None, run=subprocess.run):
        self.dispread = Path(argyll_bin) / "dispread"
        self.ccss, self.display, self.run = ccss, display, run
        self.workdir = Path(workdir or tempfile.mkdtemp(prefix="sdr-"))
        self.count = 0

    def command(self, base: Path, cal: Path) -> list[str]:
        command = [str(self.dispread), "-v", "-w", f"-d{self.display}", "-k", str(cal)]
        if self.ccss:
            command += ["-X", str(self.ccss)]
        if self.count > 1:
            command += ["-Y", "p"]  # the meter is already placed
        return command + [str(base)]

    def measure(self, patches) -> np.ndarray:
        patches = np.asarray(patches, dtype=float)
        self.count += 1
        self.workdir.mkdir(parents=True, exist_ok=True)
        base = self.workdir / f"set{self.count:02d}"
        cal = self.workdir / "linear.cal"
        cal.write_text(linear_cal_text())
        # dispread adds a white patch of its own when a set has none, so always supply one.
        sent = np.vstack([patches, np.ones(3)])
        base.with_suffix(".ti1").write_text(ti1_text(sent))
        result = self.run(self.command(base, cal))
        if result.returncode != 0:
            raise MeterError(f"dispread failed with status {result.returncode}")
        return parse_ti3(base.with_suffix(".ti3").read_text(), sent)[:-1]
