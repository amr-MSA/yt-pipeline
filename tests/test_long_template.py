from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from long_template import normalize_template_number, render_long_template
from telegram_utils import extract_template_number


def test_template_selector_defaults_safely():
    assert normalize_template_number(None) == 1
    assert normalize_template_number("0") == 0
    assert normalize_template_number("2") == 2
    assert normalize_template_number("3") == 3
    assert normalize_template_number("4") == 4
    assert normalize_template_number("رمضان") == "ramadan"
    assert normalize_template_number("9") == 1
    assert normalize_template_number("bad") == 1


def test_quoted_template_number_is_read_after_url():
    url = "https://example.com/video"
    assert extract_template_number(f'{url} "2"', url) == "2"
    assert extract_template_number("https://example.com/video", "https://example.com/video") is None


def test_named_ramadan_selector_is_read_after_url():
    url = "https://example.com/video"
    assert extract_template_number(f'{url} "رمضان"', url) == "رمضان"
    assert extract_template_number(f"{url} رمضان", url) == "رمضان"
    assert extract_template_number(f'{url} "رمضان" "2"', url) is None


def test_ramadan_template_renders_with_vertical_output():
    with tempfile.TemporaryDirectory() as directory:
        tmp_path = Path(directory)
        source = tmp_path / "source.mp4"
        output = tmp_path / "ramadan.mp4"
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=blue:size=320x180:rate=15",
                "-t", "0.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
            ],
            check=True,
        )
        assert render_long_template(str(source), str(output), "رمضان") == "ramadan"
        dimensions = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(output),
            ],
            text=True,
        ).strip()
        assert dimensions == "940x1672"


def test_template_rendering_produces_vertical_mp4():
    with tempfile.TemporaryDirectory() as directory:
        tmp_path = Path(directory)
        source = tmp_path / "source.mp4"
        output = tmp_path / "rendered.mp4"
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=red:size=320x180:rate=15",
                "-t", "0.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
            ],
            check=True,
        )
        assert render_long_template(str(source), str(output), "99") == 1
        dimensions = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(output),
            ],
            text=True,
        ).strip()
        # The artwork is normalized to an even width for H.264/YUV420.
        assert dimensions == "940x1672"
        bottom_pixel = subprocess.check_output(
            [
                "ffmpeg", "-v", "error", "-i", str(output),
                "-vf", "crop=2:2:470:1400,format=rgb24",
                "-frames:v", "1", "-f", "rawvideo", "-",
            ]
        )
        # The source must still reach the lower part of the template opening;
        # a black pixel here indicates that the old short rectangle returned.
        assert bottom_pixel[0] > 100 and bottom_pixel[1] < 100 and bottom_pixel[2] < 100


def test_former_default_is_available_as_template_four():
    assert normalize_template_number("4") == 4


def test_zero_selector_copies_source_without_template():
    with tempfile.TemporaryDirectory() as directory:
        tmp_path = Path(directory)
        source = tmp_path / "source.mp4"
        output = tmp_path / "without-template.mp4"
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=blue:size=320x180:rate=15",
                "-t", "0.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
            ],
            check=True,
        )
        assert render_long_template(str(source), str(output), "0") == 0
        assert output.read_bytes() == source.read_bytes()
