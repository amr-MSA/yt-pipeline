"""Render Long videos inside one of the channel's vertical artwork templates."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = PROJECT_DIR / "assets" / "long_templates"
# H.264 with yuv420p requires even output dimensions. The source artwork is
# 941px wide, so normalize it to an even 940px canvas before compositing.
CANVAS_W, CANVAS_H = 940, 1672

# Inner video windows measured from the supplied artwork. Template 1's opening
# runs almost to the subscribe banner, so its height is intentionally longer
# than the earlier rectangle used by the first implementation.
TEMPLATE_WINDOWS = {
    1: (181, 273, 694, 1156),
    2: (117, 267, 707, 1064),
    3: (82, 285, 730, 1088),
    # The Ramadan artwork leaves a large, undecorated vertical opening in the
    # middle. Keep the side ornaments and the subscribe/cannon footer visible.
    "ramadan": (38, 350, 864, 1000),
}

TEMPLATE_FILES = {
    1: "1.png",
    2: "2.png",
    3: "3.png",
    "ramadan": "ramadan.png",
}

# The artwork's gold frame has visibly rounded corners. Keep the existing
# rectangular behavior for templates 2 and 3 until their openings are measured.
TEMPLATE_CORNER_RADII = {1: 48, 2: 0, 3: 0, "ramadan": 0}


def normalize_template_number(value: object) -> int | str:
    """Return a supported template selector; 0 disables templating."""
    if str(value or "").strip().casefold() == "رمضان":
        return "ramadan"
    match = re.fullmatch(r"\s*([0-9]+)\s*", str(value or ""))
    if not match:
        return 1
    number = int(match.group(1))
    if number == 0:
        return 0
    return number if number in TEMPLATE_WINDOWS else 1


def _duration(path: str) -> str:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    seconds = float(result.stdout.strip())
    if seconds <= 0:
        raise RuntimeError("تعذر تحديد مدة الفيديو المصدر")
    return f"{seconds:.6f}"


def render_long_template(raw_path: str, final_path: str, template_number: object = 1) -> int | str:
    """Render raw_path, or copy it unchanged when selector is 0."""
    selected = normalize_template_number(template_number)
    os.makedirs(os.path.dirname(final_path) or ".", exist_ok=True)
    if selected == 0:
        shutil.copy2(raw_path, final_path)
        return 0

    template_path = TEMPLATE_DIR / TEMPLATE_FILES[selected]
    if not template_path.is_file():
        raise FileNotFoundError(f"قالب الفيديو غير موجود: {template_path}")

    x, y, width, height = TEMPLATE_WINDOWS[selected]
    radius = TEMPLATE_CORNER_RADII[selected]
    duration = _duration(raw_path)
    # Put the cropped source behind the artwork, then make only the measured
    # inner window transparent in the artwork so its border and decorations stay visible.
    if radius:
        center_x = x + (width - 1) / 2
        center_y = y + (height - 1) / 2
        rounded_alpha = (
            f"if(lte(hypot(max(abs(X-{center_x})-({width}/2-{radius}),0),"
            f"max(abs(Y-{center_y})-({height}/2-{radius}),0)),{radius}),0,255)"
        )
    else:
        rounded_alpha = (
            f"if(between(X,{x},{x + width - 1})*"
            f"between(Y,{y},{y + height - 1}),0,255)"
        )

    filter_complex = (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}:(iw-{width})/2:(ih-{height})/2,setsar=1[video];"
        f"color=c=black:s={CANVAS_W}x{CANVAS_H}:r=30[base];"
        f"[base][video]overlay={x}:{y}:shortest=1[composed];"
        f"[1:v]scale={CANVAS_W}:{CANVAS_H},format=rgba,"
        f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
        f"a='{rounded_alpha}'[frame];"
        f"[composed][frame]overlay=0:0:format=auto[outv]"
    )
    command = [
        "ffmpeg", "-y", "-i", raw_path, "-loop", "1", "-i", str(template_path),
        "-filter_complex", filter_complex, "-map", "[outv]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k", "-pix_fmt", "yuv420p", "-r", "30",
        "-t", duration, "-shortest", "-movflags", "+faststart", final_path,
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"فشل دمج القالب {selected}: {result.stderr[-800:]}")
    return selected
