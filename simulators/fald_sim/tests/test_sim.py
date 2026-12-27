"""The simulated dimming pipeline against numbers read from the decompiled code. Offline."""

import pytest

np = pytest.importorskip("numpy")

from fald_sim import algorithm as A  # noqa: E402
from fald_sim import firmware, optics  # noqa: E402

needs_image = pytest.mark.skipif(not firmware.IMAGE.exists(), reason="firmware image not present")


def zones(value=0):
    return np.full((A.ZONES_Y, A.ZONES_X), value, np.int64)


def test_full_zone_duty_in_hdr_and_sdr():
    hdr, _ = A.led_duty(zones(0)[:1, :1] + 0xFFFF, A.Params())
    assert hdr[0, 0] == 1600 and A.led_byte(hdr)[0, 0] == 100
    sdr = A.Params(level16=A.brightness_level16(100))
    assert sdr.level16 == 20480
    duty, _ = A.led_duty(zones(0xFFFF)[:1, :1], sdr)
    assert duty[0, 0] == 498 and A.led_byte(duty)[0, 0] == 31


def test_brightness_zero():
    assert A.brightness_level16(0) == 1792


def test_power_limit_scales_to_the_budget():
    duty, status = A.led_duty(zones(0xFFFF), A.Params())
    assert status == 0  # limited, and no zone left above 1440: stock never leaves 2 in the status word
    assert np.all(duty == 495)


def test_a_limited_frame_still_reports_a_high_zone():
    z = zones(0)
    z[:, :8] = 0xFFFF  # 128 zones at full, 8 % over the budget
    duty, status = A.led_duty(z, A.Params())
    assert (duty.max(), status) == (1485, 1)


def test_rings_are_square():
    lit = zones(0)
    lit[8, 12] = 1000 << 8
    out = A.spatial_rings(lit, (255, 2, 255, 255, 255))
    assert out[6, 10] == out[6, 12] == 998 << 8 and out[7, 11] == 0


def test_the_flat_flag_replaces_every_zone():
    z = np.random.default_rng(3).integers(0, 0xFF01, (A.ZONES_Y, A.ZONES_X))
    assert np.all(A.led_copy(z, A.Params(flat=True)) == 0xFFFF)
    assert np.all(A.led_copy(z, A.Params(flat=True, global_strength=128)) == 128 * 0xFFFF // 255)


def test_blend_average_and_maximum():
    avg, peak = zones(10), zones(200)
    assert A.blend(avg, peak, 0)[0, 0] == 10 << 8
    assert A.blend(avg, peak, 8)[0, 0] == 200 << 8
    assert A.blend(avg, peak, 4)[0, 0] == 105 << 8


def test_curve_interpolates_on_the_low_byte():
    table = np.arange(256) // 2 * 2  # steps of 2 every other entry
    z = np.array([[0x0180, 0xFF00]])
    assert A.apply_curve(z, table).tolist() == [[0x0100, table[255] << 8]]


def test_blur_of_a_lone_zone():
    z = zones()
    z[8, 12] = 0xFF00
    out = A.spatial_blur(z, (92, 48, 34, 0, 0))
    assert out[8, 12] == 0xFF00
    assert out[8, 13] == (48 * 0xFF00 + 128) >> 8
    assert out[8, 14] == (34 * 0xFF00 + 128) >> 8
    assert out[9, 13] == (48 * out[8, 13] + 128) >> 8
    assert out[8, 15] == 0


def test_temporal_filter_rate():
    # A change too small to move the frame mean past the low threshold.
    f, p = A.TemporalFilter(), A.Params()
    z = zones()
    z[0, 0] = 0xFF00
    seen = [int(f.step(z, p)[0, 0]) for _ in range(70)]
    assert next(i for i, v in enumerate(seen, 1) if v >= 0x7F80) == 18
    assert next(i for i, v in enumerate(seen, 1) if v >= 0.9 * 0xFF00) == 58


def test_temporal_filter_is_skipped_for_a_large_change_and_converges():
    f, p = A.TemporalFilter(), A.Params()
    assert np.all(f.step(zones(0xFF00), p) == 0xFF00)
    for _ in range(400):
        out = f.step(zones(0xFE00), p)
    assert np.all(out == 0xFE00)


def test_per_zone_thresholds_let_one_zone_jump():
    z = zones()
    z[0, 0] = 0xFF00
    assert A.TemporalFilter().step(z, A.Params(per_zone=True))[0, 0] == 0xFF00
    assert A.TemporalFilter().step(z, A.Params())[0, 0] < 0x1000


def test_strength_zero_fills_every_zone():
    assert np.all(A.apply_strength(zones(123), 0, 0) == 0xFF00)
    assert np.all(A.apply_strength(zones(123), 255, 0) == 123)


def test_uniform_zones_give_uniform_backlight():
    light = optics.backlight(np.full((16, 24), 1600), optics.Optics())
    assert light.min() == pytest.approx(1, abs=1e-4) == light.max()


def test_block_stats_truncates_the_average():
    frame = np.zeros((A.SCREEN_H, A.SCREEN_W), np.uint8)
    frame[0, :3] = 255
    avg, peak = A.block_stats(frame)
    assert (avg[0, 0], peak[0, 0], peak[0, 1]) == (0, 255, 0)


@needs_image
def test_image_tables_and_settings():
    fw = firmware.load()
    c, p = fw.config, A.Params()
    assert (c[6], c[7], c[0x2C]) == (A.ZONES_X, A.ZONES_Y, p.global_strength)
    assert (c[0x34], c[0x35], c[0x36], c[0x37], c[0x38], c[0x47]) == (
        p.up, p.down, p.low_th, p.high_th, p.max_speed, p.min_clamp)
    assert tuple(c[0x40:0x45]) == p.weights
    assert fw.power_budget == p.budget
    assert fw.input_curves[0] is None
    assert [int(fw.output_curves[1][i]) for i in (16, 32, 64, 128, 143)] == [40, 79, 157, 250, 255]
    assert [int(fw.output_curves[2][i]) for i in (16, 32, 64, 128, 192)] == [12, 25, 51, 120, 205]
