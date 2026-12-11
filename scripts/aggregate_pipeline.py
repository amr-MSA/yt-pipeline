"""أدوات بناء فيديو تجميعي من ملفات videos/ وروابط الرسالة."""
from __future__ import annotations

import subprocess
from pathlib import Path

import yt_dlp

from cookie_utils import temporary_cookie_file
from instagram_fallback import download_instagram, is_instagram_url


def download_clip(
    url: str,
    out_path: str,
    cookies_env: str | None,
    instagram_cookies_env: str | None = None,
) -> dict:
    if is_instagram_url(url):
        return download_instagram(url, out_path, cookies_env, instagram_cookies_env)

    options = {
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/best",
        "outtmpl": out_path,
        "merge_output_format": "mp4",
        "overwrites": True,
        "quiet": True,
        "noprogress": True,
        "js_runtimes": {"deno": {}},
    }
    with temporary_cookie_file(cookies_env) as cookie_path:
        if cookie_path:
            options["cookiefile"] = cookie_path
        with yt_dlp.YoutubeDL(options) as ydl:
            return ydl.extract_info(url, download=True) or {}


def _normalize(input_path: Path, output_path: Path) -> None:
    """يوحّد المقاس والصوت حتى يقبل FFmpeg المقاطع المختلفة في concat."""
    audio_probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=index", "-of", "csv=p=0", str(input_path)],
        capture_output=True, text=True,
    )
    has_audio = bool(audio_probe.stdout.strip())
    command = ["ffmpeg", "-y", "-i", str(input_path)]
    video_duration = None
    if not has_audio:
        duration_probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(input_path)],
            capture_output=True, text=True,
        )
        try:
            video_duration = float(duration_probe.stdout.strip())
        except ValueError:
            video_duration = None
        command += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        if video_duration and video_duration > 0:
            command += ["-t", f"{video_duration:.6f}"]
    command += [
        "-map", "0:v:0", "-map", "1:a:0" if not has_audio else "0:a:0",
        "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,"
               "pad=1280:720:(ow-iw)/2:(oh-ih)/2:black,format=yuv420p",
        "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "160k",
        "-movflags", "+faststart", str(output_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"فشل توحيد الفيديو {input_path.name}: {result.stderr[-700:]}")


def _probe_dimensions(input_path: Path) -> dict:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", str(input_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    import json

    streams = json.loads(result.stdout).get("streams", [])
    return streams[0] if streams else {}


def _add_aggregate_watermark(input_path: Path, output_path: Path) -> None:
    """يضيف علامة القناة إلى ملفات /agg فقط، في زاوية آمنة بخلفية شفافة جزئياً."""
    watermark = (
        "drawtext=font=DejaVu Sans:text=@3rabNation:fontsize=26:fontcolor=white:"
        "box=1:boxcolor=black@0.45:boxborderw=8:x=w-tw-32:y=26"
    )
    result = subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(input_path), "-map", "0:v:0", "-map", "0:a:0",
            "-vf", watermark, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
            str(output_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"فشل إضافة علامة /agg المائية: {result.stderr[-900:]}")


def build_aggregate_video(
    sequence: list[dict],
    videos_dir: str,
    work_dir: str,
    cookies_env: str | None,
    source_infos: list[dict] | None = None,
    instagram_cookies_env: str | None = None,
) -> str:
    """يبني ملف mp4 نهائياً ويحافظ على ترتيب sequence كما ورد في الرسالة."""
    videos = Path(videos_dir)
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    normalized: list[Path] = []
    if source_infos is not None:
        source_infos.clear()

    skipped_indices: set[int] = set()
    for index, token in enumerate(sequence):
        if index in skipped_indices:
            # Keep source_infos aligned with the original sequence so the
            # description never assigns a later source to the wrong item.
            if source_infos is not None:
                source_infos.append({})
            print(f"[AGG] تجاهل المقطع المحلي التالي بعد فشل المقطع السابق: {token.get('value', '')}", flush=True)
            continue
        source = token["value"]
        if token["kind"] == "local":
            source_path = videos / f"{source}.mp4"
            if not source_path.is_file():
                raise FileNotFoundError(
                    f"الملف المحلي videos/{source}.mp4 غير موجود. أضفه إلى المستودع ثم أعد المحاولة."
                )
        else:
            source_path = work / f"source_{index}.mp4"
            try:
                if instagram_cookies_env is None:
                    info = download_clip(source, str(source_path), cookies_env)
                else:
                    info = download_clip(
                        source,
                        str(source_path),
                        cookies_env,
                        instagram_cookies_env,
                    )
                if not source_path.is_file():
                    candidates = sorted(work.glob(f"source_{index}.*"))
                    if candidates:
                        source_path = candidates[0]
                if not source_path.is_file():
                    raise FileNotFoundError("لم ينتج yt-dlp ملف المقطع البعيد.")
            except Exception as exc:
                if source_infos is not None:
                    source_infos.append({})
                next_index = index + 1
                if next_index < len(sequence) and sequence[next_index].get("kind") == "local":
                    skipped_indices.add(next_index)
                print(
                    f"[AGG] تعذر جلب المقطع {index + 1}؛ سيتم تجاهله مع الرقم المحلي التالي إن وجد: {exc}",
                    flush=True,
                )
                continue
            if source_infos is not None:
                source_infos.append(info if isinstance(info, dict) else {})
        if token["kind"] == "local" and source_infos is not None:
            source_infos.append(_probe_dimensions(source_path))
        if not source_path.is_file():
            raise FileNotFoundError(f"لم ينتج ملف للفيديو رقم {index + 1}.")
        target = work / f"normalized_{index:03d}.mp4"
        try:
            _normalize(source_path, target)
        except Exception:
            if token["kind"] == "remote":
                if source_infos is not None:
                    source_infos[-1] = {}
                next_index = index + 1
                if next_index < len(sequence) and sequence[next_index].get("kind") == "local":
                    skipped_indices.add(next_index)
                print(f"[AGG] فشل تجهيز المقطع البعيد {index + 1}؛ تم تخطيه بأمان.", flush=True)
                continue
            raise
        normalized.append(target)

    if not normalized:
        raise RuntimeError("لم يبق أي مقطع صالح لبناء التجميع بعد التخطي.")

    concat_file = work / "concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{path.as_posix().replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for path in normalized)
        + "\n",
        encoding="utf-8",
    )
    merged = work / "aggregate_merged.mp4"
    result = subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
         "-c", "copy", "-movflags", "+faststart", str(merged)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"فشل دمج المقاطع: {result.stderr[-900:]}")
    output = work / "aggregate_final.mp4"
    _add_aggregate_watermark(merged, output)
    return str(output)
