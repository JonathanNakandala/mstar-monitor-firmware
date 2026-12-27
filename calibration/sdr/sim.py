"""A simulated monitor and meter. The messages behave as read from the monitor's program; the order of the stages, the
interpolation and the panel are assumptions. A pass against this shows that the tool agrees with itself, not that a real
monitor behaves this way. Every value here is made up."""

import copy
from pathlib import Path

import numpy as np
from fwtool import private
from fwtool.eeprom import regions
from fwtool.eeprom.manifest import MANIFEST, Entry, Manifest, sha256
from liveloop.cie import rgb_to_xyz
from usb.ddcci import READ_SEED, WRITE_SEED, checksum, request

from . import encode as enc
from . import fit, slots

# A panel that does not exist: a little smaller than Display P3 in red, and with a white that is off on purpose.
PANEL_PRIMARIES = ((0.674, 0.318), (0.210, 0.705), (0.149, 0.056))
PANEL_WHITE = (0.303, 0.319)


def empty_record() -> bytearray:
    return bytearray(enc.RECORD_SIZE)


def made_up_record(off: tuple[str, ...] = ()) -> bytearray:
    """A slot with an earlier calibration that nobody made. `off`: stages that are switched off and all zero."""
    base = fit.identity()
    base.final = base.final * 0.97
    values = dict(base.codes(), matrix=np.array(enc.matrix_codes([[0.9, 0.05, 0.02], [0.01, 0.97, -0.01], [0, 0.02, 0.92]])),
                  brightness=np.array(40), contrast=np.array(70))
    record = empty_record()
    for name, value in values.items():
        if name in off:
            continue
        at, kind = {"matrix": (enc.MATRIX_OFFSET, "<i2"), "brightness": (enc.BRIGHTNESS_OFFSET, "u1"),
                    "contrast": (enc.CONTRAST_OFFSET, "u1")}.get(name) or (enc.TABLES[name].record_offset, "<u2")
        data = np.asarray(value).astype(kind).tobytes()
        record[at : at + len(data)] = data
        record[slots.FLAGS[name]] = 1
    record[slots.FLAG_COUNT] = sum(record[: slots.FLAG_COUNT])
    record[enc.RECORD_SIZE - 2] = 1  # a byte that no message of this tool touches
    return record


def write_eeprom_backup(directory: Path, monitor: "SimMonitor", unit: str) -> Path:
    """What `fwtool backup eeprom` would leave of the simulated monitor: complete and checked, all made up."""
    private.make(directory)
    ranges = {}
    for region in regions.REGIONS:
        data = bytes([0xFF]) * region.length
        if region.name.startswith("cal_slot"):
            data = bytes(monitor.slots[int(region.name[-1]) + 1]).ljust(region.length, b"\xff")
        private.write_new(directory / f"{region.name}.bin", data)
        ranges[region.name] = Entry(offset=region.start, length=region.length, verified=True, sha256=sha256(data))
    manifest = Manifest(firmware=0x2902, label=unit, model="made up", complete=True, ranges=ranges)
    private.write_new(directory / MANIFEST, manifest.model_dump_json(indent=2).encode())
    return directory


class SimMonitor:
    """Transport for monitor.Monitor, with the F0/F1 handler's behaviour."""

    def __init__(self, gammas=(2.25, 2.18, 2.32), peak=250.0, black=0.15, bits=10,
                 upstream_gain=1.0, link_bits=10, black_clip=0.0):
        self.gammas, self.bits, self.upstream_gain = gammas, bits, upstream_gain
        # link_bits: depth that reaches the monitor. black_clip: signal below this shows black.
        self.link_bits, self.black_clip = link_bits, black_clip
        self.matrix_xyz = rgb_to_xyz(PANEL_PRIMARIES, PANEL_WHITE) * (peak - black)
        self.black = self.matrix_xyz @ np.ones(3) * black / peak
        self.slots = {1: empty_record(), 2: empty_record()}
        self.staging = empty_record()
        self.loaded = 0  # the slot whose record is in the working memory
        self.preset = 0
        self.hdr = 0
        self.brightness, self.contrast = 63, 75
        self.hardware: dict = {}
        self.checksum = 0
        self.saves = 0
        self.sent: list[bytes] = []
        self.pending = b""
        self.corrupt_next_write = False

    # selecting a preset

    def select(self, preset: int) -> None:
        """Get VCP F0 value: 5 CAL1, 6 CAL2, 0 anything else."""
        self.preset = preset
        self.hardware = {}
        if preset in (5, 6):
            self._load(preset - 4)

    def _load(self, slot: int) -> None:
        record = self.slots[slot]
        count = sum(1 for b in record[:14] if b == 1)
        if count == 0 or count != record[14]:
            self.staging[:15] = bytes(15)
            self.loaded = 0
            return
        if self.loaded != slot:
            self.staging[:] = record
            self.loaded = slot
        for table in enc.TABLES.values():
            if self.staging[table.record_flag] == 1:
                self._apply_table(table)
        if self.staging[enc.MATRIX_FLAG] == 1:
            self._apply_matrix()

    def _table(self, table: enc.Table) -> np.ndarray:
        raw = self.staging[table.record_offset : table.record_offset + 3 * table.channel_bytes]
        return np.frombuffer(bytes(raw), dtype="<u2").reshape(3, table.entries)

    def _apply_table(self, table: enc.Table) -> None:
        values = self._table(table).astype(float)
        if table is enc.PRE:
            values = values[:, ::4]
        self.hardware[table.name] = values / table.scale  # clipped where used

    def _apply_matrix(self) -> None:
        raw = bytes(self.staging[enc.MATRIX_OFFSET : enc.MATRIX_OFFSET + 18])
        codes = np.frombuffer(raw, dtype="<i2").reshape(3, 3)
        self.hardware["matrix"] = codes / enc.MATRIX_ONE

    # picture

    def show(self, rgb) -> np.ndarray:
        """XYZ on screen for one patch of code values in 0..1."""
        top = 2**self.link_bits - 1
        v = np.round(np.asarray(rgb, dtype=float) * top) / top * self.upstream_gain
        v = np.clip((v - self.black_clip) / (1 - self.black_clip), 0, 1)
        hw = self.hardware
        if "degamma" in hw:
            v = np.clip([np.interp(v[c], np.linspace(0, 1, 256), hw["degamma"][c])
                         for c in range(3)], 0, 1)
        if "matrix" in hw:
            v = np.clip(hw["matrix"] @ v, 0, 1)
        for name in ("gamma", "final"):
            if name in hw:
                x = (np.linspace(0, 1, 256) if name == "gamma"
                     else np.arange(1024) / enc.FINAL_ONE)
                v = np.clip([np.interp(v[c], x, hw[name][c]) for c in range(3)], 0, 1)
        steps = 2**self.bits - 1
        v = np.round(v * steps) / steps
        light = np.array([_response(v[c], self.gammas[c]) for c in range(3)])
        return self.black + self.matrix_xyz @ light

    # DDC/CI

    def send(self, data: bytes) -> None:
        payload = data[2:-1]
        assert data == request(payload), "bad frame"
        self.sent.append(payload)
        if payload[0] == 0x03:  # Set VCP has no reply
            assert payload[1] == 0xF0
            self.select(payload[3])
            self.pending = b""
            return
        self.pending = self._reply(self._handle(payload))

    def receive(self, length: int) -> bytes:
        reply, self.pending = self.pending, b""
        if not reply:
            raise TimeoutError("nothing to read")
        return reply.ljust(length, b"\0")[:length]

    def close(self) -> None:
        pass

    @staticmethod
    def _reply(body: bytes) -> bytes:
        message = bytes([WRITE_SEED, 0x80 | len(body)]) + body
        return message + bytes([checksum(READ_SEED, message)])

    def _handle(self, p: bytes) -> bytes:
        if p[0] == 0x01:
            values = {0x10: self.brightness, 0x12: self.contrast, 0xF0: self.preset,
                      0xEA: 0xFE00 | self.hdr, 0xE2: {5: 0x0A, 6: 0x15}.get(self.preset, 0),
                      0xC9: 0x2902}
            value = values[p[1]]
            return bytes([0x02, 0, p[1], 0, 0, 100, value >> 8, value & 0xFF])
        kind, sub = p[0], p[1]
        assert kind in (0xF0, 0xF1)
        if sub == enc.SUB_SAVE:
            if self.preset in (5, 6):  # for F1 too: on the real monitor this "read" saves
                self.staging[14] = sum(1 for b in self.staging[:14] if b == 1)
                self.slots[self.preset - 4] = copy.copy(self.staging)
                self.saves += 1
            return b""
        if sub == enc.SUB_CHECKSUM:
            return bytes([self.checksum, 0])
        if sub == enc.SUB_DATE:
            return bytes([0xF1, 0x40, 1, p[2], 0, 0, 0, 0, 0])
        if sub in (enc.SUB_BRIGHTNESS, enc.SUB_CONTRAST):
            offset, flag = ((enc.BRIGHTNESS_OFFSET, enc.BRIGHTNESS_FLAG)
                            if sub == enc.SUB_BRIGHTNESS
                            else (enc.CONTRAST_OFFSET, enc.CONTRAST_FLAG))
            if kind == 0xF1:
                return bytes([0, self.staging[offset]])
            self.staging[offset], self.staging[flag] = p[3], 1
            return b""
        if sub == enc.SUB_MATRIX:
            stored = self.staging[enc.MATRIX_OFFSET : enc.MATRIX_OFFSET + 18]
            if kind == 0xF1:
                return b"".join(stored[i : i + 2][::-1] for i in range(0, 18, 2))
            values = enc.decode_matrix(bytes(p[2:]))
            self.staging[enc.MATRIX_OFFSET : enc.MATRIX_OFFSET + 18] = b"".join(
                (v & 0xFFFF).to_bytes(2, "little") for v in values)
            self.staging[enc.MATRIX_FLAG] = 1
            self._apply_matrix()
            return b""
        table = next(t for t in enc.TABLES.values() if t.sub == sub)
        channel, count, offset = p[2], p[3], p[4] << 8 | p[5]
        start = table.record_offset + channel * table.channel_bytes + offset
        if kind == 0xF1:
            raw = self.staging[start : start + count]
            return b"".join(raw[i : i + 2][::-1] for i in range(0, count, 2))
        data = p[6:]
        self.checksum = enc.xor(data)
        stored = b"".join(data[i : i + 2][::-1] for i in range(0, count, 2))
        if self.corrupt_next_write:
            self.corrupt_next_write = False
            stored = bytes([stored[0] ^ 1]) + stored[1:]
            self.checksum ^= 1
        self.staging[start : start + count] = stored
        self.staging[table.record_flag] = 1
        if channel == 2 and offset + count == table.channel_bytes:
            self._apply_table(table)
        return b""


def _response(v: float, gamma: float) -> float:
    """Not quite a power law: a little S shape, as LCD panels have."""
    s = v**gamma
    return float(s + 0.03 * s * (1 - s) * (2 * s - 1))


class SimMeter:
    """Reads the simulated screen, with proportional and floor noise. `bits` is the depth of the
    patches; `drift` the relative gain in light from one reading to the next."""

    def __init__(self, monitor: SimMonitor, noise: float = 0.001, floor: float = 0.002,
                 seed: int = 1, bits: int = 10, drift: float = 0.0):
        self.monitor, self.noise, self.floor = monitor, noise, floor
        self.bits, self.drift, self.count = bits, drift, 0
        self.rng = np.random.default_rng(seed)

    def measure(self, patches) -> np.ndarray:
        top = 2**self.bits - 1
        out = np.array([self.monitor.show(np.round(np.asarray(p, dtype=float) * top) / top)
                        for p in patches])
        out *= 1 + self.drift * (self.count + np.arange(len(out)))[:, None]
        self.count += len(out)
        out *= 1 + self.noise * self.rng.standard_normal((len(out), 1))
        out += self.floor * self.rng.standard_normal(out.shape)
        return np.maximum(out, 0)
