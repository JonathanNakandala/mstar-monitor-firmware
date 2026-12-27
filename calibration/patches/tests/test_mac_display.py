"""mac_display.apply against a fake tool: no display, nothing compiled."""

import mac_display
import pytest


class Fake:
    def __init__(self, hdr, brightness=0.8, obeys=True):
        self.hdr, self.brightness, self.obeys, self.calls = hdr, brightness, obeys, []

    def __call__(self, args):
        self.calls.append(args)
        if self.obeys and args[0] == "hdr":
            self.hdr = args[1] == "on"
        if self.obeys and args[0] == "brightness":
            self.brightness = float(args[1])
        return {"hdr": self.hdr, "brightness": self.brightness if self.hdr else None}


def test_switches_hdr_before_the_slider():
    fake = Fake(hdr=False)
    assert mac_display.apply("on", 1.0, run=fake) == {"hdr": True, "brightness": 1.0}
    assert fake.calls == [["status"], ["hdr", "on"], ["brightness", "1"]]


def test_leaves_a_matching_state_alone():
    fake = Fake(hdr=False)
    mac_display.apply("off", run=fake)
    assert fake.calls == [["status"]]


@pytest.mark.parametrize("fake, hdr, brightness", [
    (Fake(hdr=False), None, 0.5),           # no slider in SDR
    (Fake(hdr=True, obeys=False), "off", None),
    (Fake(hdr=True, obeys=False), None, 0.5),
])
def test_refuses_what_did_not_take(fake, hdr, brightness):
    with pytest.raises(RuntimeError):
        mac_display.apply(hdr, brightness, run=fake)
