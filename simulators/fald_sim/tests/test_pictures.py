"""The picture loader and the `fald_sim.picture` command, on files made here."""

import struct
import zlib

import pytest

np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")

from fald_sim import picture, pictures  # noqa: E402
from fald_sim.pictures import PictureError, load  # noqa: E402

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png16(path, samples: np.ndarray, extra: bytes = b"", interlace: int = 0):
    """A 16-bit PNG using every filter type in turn."""
    height, width, channels = samples.shape
    colour = {1: 0, 2: 4, 3: 2, 4: 6}[channels]
    raw, previous, bpp = b"", np.zeros(width * channels * 2, int), channels * 2
    for y in range(height):
        row = np.frombuffer(samples[y].astype(">u2").tobytes(), np.uint8).astype(int)
        left = np.r_[np.zeros(bpp, int), row[:-bpp]]
        corner = np.r_[np.zeros(bpp, int), previous[:-bpp]]
        p = left + previous - corner
        pa, pb, pc = abs(p - left), abs(p - previous), abs(p - corner)
        paeth = np.where((pa <= pb) & (pa <= pc), left, np.where(pb <= pc, previous, corner))
        kind = y % 5
        predicted = [row * 0, left, previous, (left + previous) // 2, paeth][kind]
        raw += bytes([kind]) + ((row - predicted) & 255).astype(np.uint8).tobytes()
        previous = row
    head = struct.pack(">IIBBBBB", width, height, 16, colour, 0, 0, interlace)
    path.write_bytes(SIGNATURE + chunk(b"IHDR", head) + extra + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return path


@pytest.mark.parametrize("channels", [1, 2, 3, 4])
def test_16_bit_png_keeps_all_bits(tmp_path, channels):
    samples = np.random.default_rng(channels).integers(0, 65536, (37, 23, channels), np.uint16)
    path = png16(tmp_path / "a.png", samples)
    got, _ = pictures._decode(path, "srgb", False, [])
    assert got.dtype == np.uint16 and np.array_equal(got, samples)


@pytest.mark.parametrize("mode", ["L", "LA", "RGB", "RGBA", "P", "1"])
@pytest.mark.parametrize("suffix", ["png", "jpg"])
def test_8_bit_modes(tmp_path, mode, suffix):
    if suffix == "jpg" and mode not in ("L", "RGB"):
        pytest.skip("JPEG has no such mode")
    path = tmp_path / f"a.{suffix}"
    Image.new("RGB", (64, 36), (255, 255, 255)).convert(mode).save(path)
    got = load(path, white=100)
    assert got.light[0].shape == (2160, 3840) and len(got.light) == (1 if mode in ("L", "LA") else 3)
    assert got.light[0][1080, 1920] == pytest.approx(100, rel=0.02)
    assert any("sRGB" in n for n in got.notes)


def test_alpha_goes_over_black(tmp_path):
    Image.new("RGBA", (16, 9), (255, 255, 255, 0)).save(tmp_path / "a.png")
    got = load(tmp_path / "a.png")
    assert got.light[0].max() == 0 and any("black" in n for n in got.notes)


@pytest.mark.parametrize("size", [(1, 1), (16384, 1), (1, 16384), (3840, 2160), (100, 1000), (7680, 4320)])
def test_any_size_fits_and_fills(tmp_path, size):
    Image.new("L", size, 255).save(tmp_path / "a.png")
    for fit in ("fit", "fill"):
        got = load(tmp_path / "a.png", fit=fit)
        assert got.light[0].shape == (2160, 3840) and got.light[0][1078:1082, 1918:1922].max() > 200
    bars = load(tmp_path / "a.png").light[0] == 0
    assert bars.any() == (size[0] / size[1] != 16 / 9)


def test_pq_is_absolute(tmp_path):
    code = 0.5081  # about 100 cd/m2
    path = png16(tmp_path / "a.png", np.full((9, 16, 3), round(code * 65535), np.uint16))
    got = load(path, "pq")
    assert got.light[1][1000, 1000] == pytest.approx(100, rel=0.01) and got.white == pytest.approx(100, rel=0.01)
    assert any("PQ" in n for n in got.notes)


def test_colour_tags_are_not_guessed(tmp_path):
    grey = np.full((9, 16, 3), 30000, np.uint16)
    pq = png16(tmp_path / "pq.png", grey, chunk(b"cICP", bytes([9, 16, 0, 1])))
    with pytest.raises(PictureError, match="--transfer pq"):
        load(pq)
    assert load(pq, "pq").light
    hlg = png16(tmp_path / "hlg.png", grey, chunk(b"cICP", bytes([9, 18, 0, 1])))
    with pytest.raises(PictureError, match="HLG"):
        load(hlg)
    linear = png16(tmp_path / "lin.png", grey, chunk(b"gAMA", struct.pack(">I", 100000)))
    with pytest.raises(PictureError, match="gamma"):
        load(linear)
    assert any("IGNORED" in n for n in load(linear, ignore_profile=True).notes)
    profiled = png16(tmp_path / "icc.png", grey, chunk(b"iCCP", b"x\0\0" + zlib.compress(b"not a profile")))
    with pytest.raises(PictureError, match="colour profile"):
        load(profiled)


def test_icc_profile_is_converted_and_a_bad_one_refused(tmp_path):
    cms = pytest.importorskip("PIL.ImageCms")
    good = cms.ImageCmsProfile(cms.createProfile("sRGB")).tobytes()
    Image.new("RGB", (16, 9), (200, 100, 50)).save(tmp_path / "a.png", icc_profile=good)
    assert any("converted to sRGB" in n for n in load(tmp_path / "a.png").notes)
    Image.new("RGB", (16, 9)).save(tmp_path / "b.png", icc_profile=b"junk")
    with pytest.raises(PictureError, match="colour profile"):
        load(tmp_path / "b.png")


def test_a_gain_map_is_announced(tmp_path):
    Image.new("RGB", (16, 9)).save(tmp_path / "a.jpg", comment=b"hdrgm:Version")
    assert any("gain map" in n for n in load(tmp_path / "a.jpg").notes)


def test_broken_and_unsupported_files(tmp_path):
    good = tmp_path / "good.png"
    Image.fromarray(np.random.default_rng(0).integers(0, 256, (90, 160), np.uint8)).save(good)
    (tmp_path / "cut.png").write_bytes(good.read_bytes()[:200])
    (tmp_path / "junk.png").write_bytes(b"not a picture")
    Image.new("L", (8, 8)).save(tmp_path / "a.bmp")
    deep = np.zeros((9, 16, 3), np.uint16)
    short = png16(tmp_path / "short.png", deep)
    short.write_bytes(short.read_bytes().replace(struct.pack(">II", 16, 9), struct.pack(">II", 16, 99), 1))
    png16(tmp_path / "lace.png", deep, interlace=1)
    head = struct.pack(">IIBBBBB", 100000, 100000, 8, 0, 0, 0, 0)
    (tmp_path / "huge.png").write_bytes(SIGNATURE + chunk(b"IHDR", head) + chunk(b"IEND", b""))
    for name in ("cut.png", "junk.png", "a.bmp", "short.png", "lace.png", "huge.png", "missing.png"):
        with pytest.raises(PictureError):
            load(tmp_path / name)
    with pytest.raises(PictureError, match="needs a PNG"):
        Image.new("RGB", (8, 8)).save(tmp_path / "a.jpg")
        load(tmp_path / "a.jpg", "pq")


def test_sequence_files_are_in_number_order(tmp_path):
    for n in (10, 2, 1):
        Image.new("L", (16, 9)).save(tmp_path / f"f_{n}.png")
    want = ["f_1.png", "f_2.png", "f_10.png"]
    assert [p.name for p in pictures.sequence_files(tmp_path)] == want
    assert [p.name for p in pictures.sequence_files(tmp_path / "f_*.png")] == want
    with pytest.raises(PictureError):
        pictures.sequence_files(tmp_path / "nothing")


def scene_file(tmp_path, x=8):
    a = np.zeros((216, 384, 3), np.uint8)
    a[100:116, x : x + 16] = 255
    path = tmp_path / f"s_{x}.png"
    Image.fromarray(a).save(path)
    return path


def test_the_command_writes_pictures_and_scores(tmp_path, capsys):
    path, out = scene_file(tmp_path, 100), tmp_path / "out"
    assert picture.main(["--image", str(path), "--zones", "8x1", "--compare", "zones=32x18", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "ASSUMED" in text and "read as sRGB" in text and "glow reaches" in text
    for name in ("comparison.png", "ideal.png", "seen_a.png", "zones_b.png", "light_a.png", "scores.json"):
        assert (out / name).is_file(), name
    levels = np.loadtxt(out / "zone_levels_b.csv", delimiter=",")
    assert levels.shape == (18, 32) and levels.max() > 0


def test_a_sequence_and_a_profile(tmp_path, capsys):
    for x in (20, 200):
        scene_file(tmp_path, x)
    out = tmp_path / "out"
    assert picture.main(["--image", str(tmp_path / "s_*.png"), "--hold", "3", "--profile", "ktc-gp27u",
                         "--out", str(out)]) == 0
    assert "last of 2 pictures" in capsys.readouterr().out and (out / "seen.png").is_file()


@pytest.mark.parametrize("bad", [["--zones", "0x1"], ["--profile", "no"], ["--power-limit", "2"],
                                 ["--compare", "colour=red"], ["--hold", "0"], ["--sigma", "-1"]])
def test_the_command_says_what_is_wrong(tmp_path, capsys, bad):
    assert picture.main(["--image", str(scene_file(tmp_path)), "--out", str(tmp_path / "o"), *bad]) == 1
    assert capsys.readouterr().err.startswith("fald_sim.picture:")


def test_a_moving_built_in_scene(tmp_path, capsys):
    assert picture.main(["--scene", "vid_blink", "--zones", "8x1", "--firmware", "none", "--out", str(tmp_path)]) == 0
    assert "last of 120 pictures" in capsys.readouterr().out
