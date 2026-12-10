from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from aggregate_template import render_aggregate_template, source_orientation
from telegram_utils import extract_template_number, parse_aggregate_command


def test_aggregate_layout_defaults_to_landscape_and_accepts_arabic_modes():
    assert parse_aggregate_command("/agg \"عنوان\" https://example.com/a")["layout"] == "landscape"
    assert parse_aggregate_command("/agg عريض \"عنوان\" https://example.com/a")["layout"] == "landscape"
    assert parse_aggregate_command("/agg طويل \"عنوان\" https://example.com/a")["layout"] == "portrait"


def test_template_numbers_and_aggregate_clip_numbers_do_not_conflict():
    url = "https://example.com/a"
    assert extract_template_number(f'{url} "2"', url) == "2"
    assert extract_template_number(f"{url} ٣", url) == "3"
    assert extract_template_number(f'{url} "2" "3"', url) is None

    aggregate = parse_aggregate_command(
        f'/agg "عنوان" 1 {url} 2 1 {url}'
    )
    assert [item["value"] for item in aggregate["sequence"]] == [
        "1", url, "2", "1", url
    ]
    assert [item["kind"] for item in aggregate["sequence"]] == [
        "local", "remote", "local", "local", "remote"
    ]


def test_first_source_orientation_is_inspected_once():
    assert source_orientation([{"width": 1080, "height": 1920}, {"width": 1920, "height": 1080}]) == "portrait"
    assert source_orientation([{"width": 1920, "height": 1080}, {"width": 1080, "height": 1920}]) == "landscape"
    assert source_orientation([{}]) == "unknown"


def test_both_aggregate_templates_render_with_fixed_output_shapes():
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        source = tmp / "source.mp4"
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=15",
                "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                "-shortest", "-t", "0.5", "-c:v", "libx264", "-c:a", "aac",
                "-pix_fmt", "yuv420p", str(source),
            ],
            check=True,
        )
        for layout, expected in (("landscape", "1672x940"), ("portrait", "940x1672")):
            output = tmp / f"{layout}.mp4"
            selected, orientation = render_aggregate_template(
                str(source), str(output), layout, [{"width": 1080, "height": 1920}]
            )
            assert selected == layout
            assert orientation == "portrait"
            dimensions = subprocess.check_output(
                [
                    "ffprobe", "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(output),
                ],
                text=True,
            ).strip()
            assert dimensions == expected
