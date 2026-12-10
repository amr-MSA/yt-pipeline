"""Render aggregate videos inside the wide or tall aggregate artwork."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = PROJECT_DIR / "assets" / "aggregate_templates"
LAYOUTS = {
    # H.264/YUV420 requires even dimensions; the source artwork is 1672x941
    # and 941x1672, so the one-pixel odd edge is removed during encoding.
    "landscape": {"template": "wide.png", "width": 1672, "height": 940},
    "portrait": {"template": "tall.png", "width": 940, "height": 1672},
}


def normalize_layout(value: object) -> str:
    return "portrait" if str(value).strip().lower() in {"portrait", "طويل", "tall"} else "landscape"


def source_orientation(source_infos: list[dict] | None) -> str:
    """Inspect only the first source and classify it as portrait or landscape."""
    first = (source_infos or [{}])[0]
    try:
        width = float(first.get("width") or 0)
        height = float(first.get("height") or 0)
    except (TypeError, ValueError):
        return "unknown"
    if width <= 0 or height <= 0:
        return "unknown"
    return "portrait" if height > width else "landscape"


def render_aggregate_template(
    raw_path: str,
    final_path: str,
    layout: object = "landscape",
    source_infos: list[dict] | None = None,
) -> tuple[str, str]:
    """Fill the selected artwork using one fixed crop measured from the first clip."""
    selected = normalize_layout(layout)
    spec = LAYOUTS[selected]
    template_path = TEMPLATE_DIR / spec["template"]
    if not template_path.is_file():
        raise FileNotFoundError(f"قالب التجميع غير موجود: {template_path}")
    os.makedirs(os.path.dirname(final_path) or ".", exist_ok=True)
    width, height = spec["width"], spec["height"]
    # The aggregate builder has already normalized every clip. This crop is applied
    # once to the merged stream, so all clips use identical dimensions and framing.
    filter_complex = (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}:(iw-{width})/2:(ih-{height})/2,setsar=1[video];"
        f"[1:v]scale={width}:{height},format=rgba,colorkey=0xFFFFFF:0.08:0.0[frame];"
        f"[video][frame]overlay=0:0:format=auto[outv]"
    )
    command = [
        "ffmpeg", "-y", "-i", raw_path, "-loop", "1", "-i", str(template_path),
        "-filter_complex", filter_complex, "-map", "[outv]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-pix_fmt", "yuv420p", "-r", "30",
        "-shortest", "-movflags", "+faststart", final_path,
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"فشل تطبيق قالب التجميع {selected}: {result.stderr[-900:]}")
    return selected, source_orientation(source_infos)
