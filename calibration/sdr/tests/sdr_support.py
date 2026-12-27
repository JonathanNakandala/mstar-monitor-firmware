"""A simulated monitor, someone who answers the questions, and backups of it. Everything is made up."""

from sdr import slots, workflow
from sdr.monitor import Monitor
from sdr.sim import SimMeter, SimMonitor, made_up_record, write_eeprom_backup
from sdr.targets import Target

SLOT, UNIT = 2, "test-monitor"


class Person:
    """Selects a preset in the simulated menu when asked, and types the sentence asked for (or what `typed` makes of it)."""

    def __init__(self, sim, typed=lambda sentence: sentence):
        self.sim, self.typed, self.prompts = sim, typed, []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if "select Color Space > CAL" in prompt:
            self.sim.select(4 + int(prompt.split("> CAL")[1][0]))
        return self.typed(prompt.split("Type ")[1].split(" to ")[0]) if "Type " in prompt else ""


class Rig:
    """`off`: stages that are off in the slot. `used` False: the slot is empty."""

    def __init__(self, path, slot: int = SLOT, off=(), used: bool = True, **sim):
        self.path, self.slot = path, slot
        self.sim = SimMonitor(**sim)
        if used:
            self.sim.slots[slot] = made_up_record(off)
        self.original = bytes(self.sim.slots[slot])
        self.monitor, self.person = Monitor(self.sim, delay=0), Person(self.sim)
        self.eeprom = write_eeprom_backup(path / "eeprom", self.sim, UNIT)
        self.record = slots.record_from_eeprom(self.eeprom, slot, UNIT)

    def backup(self, name: str = "slot", record=True, **options) -> slots.SlotBackup:
        return slots.backup(self.monitor, self.slot, self.path / name, self.person, self.record if record else None, **options)

    def calibrate(self, old, target: str = "display-p3", luminance: float = 120.0, meter=None, **options) -> dict:
        options = {"eeprom_record": self.record, "save": True, "log": lambda _: None} | options
        return workflow.calibrate(self.monitor, meter or SimMeter(self.sim), self.slot, Target.named(target, luminance), old,
                                  self.person, **options)

    def restore(self) -> None:
        workflow.restore(self.monitor, self.slot, self.record, self.person, log=lambda _: None)

    @property
    def writes(self) -> list[bytes]:
        return [p for p in self.sim.sent if p[0] == 0xF0]
