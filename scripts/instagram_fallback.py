"""Fallback downloaders for Instagram URLs.

Order is deliberate:
1. Existing yt-dlp path (including the repository's normal cookies).
2. yt-dlp with the dedicated INSTAGRAM_COC secret.
3. Anonymous Instaloader for public posts/reels only.
"""
from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import yt_dlp

from cookie_utils import temporary_cookie_file


_INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}
_SHORTCODE_RE = re.compile(r"/(?:reel|reels|p|tv)/(?P<shortcode>[^/?#&]+)", re.IGNORECASE)


def is_instagram_url(url: str) -> bool:
    try:
        return (urlsplit(url).hostname or "").lower().rstrip(".") in _INSTAGRAM_HOSTS
    except ValueError:
        return False


def _yt_dlp_options(out_path: str | None = None) -> dict:
    options = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "js_runtimes": {"deno": {}},
    }
    if out_path:
        options.update({
            "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/best",
            "outtmpl": out_path,
            "merge_output_format": "mp4",
            "overwrites": True,
            "noprogress": True,
        })
        options["quiet"] = True
    return options


def _run_ytdlp(url: str, out_path: str | None, cookies: str | None) -> dict:
    options = _yt_dlp_options(out_path)
    with temporary_cookie_file(cookies) as cookie_path:
        if cookie_path:
            options["cookiefile"] = cookie_path
        with yt_dlp.YoutubeDL(options) as ydl:
            return ydl.extract_info(url, download=bool(out_path)) or {}


def _shortcode(url: str) -> str:
    match = _SHORTCODE_RE.search(url)
    if not match:
        raise ValueError("تعذر استخراج shortcode من رابط Instagram")
    return match.group("shortcode")


def _run_instaloader(url: str, out_path: str | None) -> dict:
    """Try anonymous Instaloader; Instagram must expose the post publicly."""
    try:
        import instaloader
    except ImportError as exc:
        raise RuntimeError("تبعية Instaloader غير مثبتة") from exc

    shortcode = _shortcode(url)
    with tempfile.TemporaryDirectory(prefix="instagram-instaloader-") as temp_dir:
        loader = instaloader.Instaloader(
            dirname_pattern=str(Path(temp_dir) / "{target}"),
            filename_pattern="{shortcode}",
            download_pictures=False,
            download_video_thumbnails=False,
            save_metadata=False,
            compress_json=False,
            quiet=True,
        )
        post = instaloader.Post.from_shortcode(loader.context, shortcode)
        if not post.is_video:
            raise RuntimeError("Instaloader وجد منشورًا لا يحتوي على فيديو قابل للتنزيل")
        if out_path:
            loader.download_post(post, target="post")
            candidates = sorted(Path(temp_dir).rglob("*.mp4"))
            if not candidates:
                raise FileNotFoundError("Instaloader لم ينتج ملف MP4")
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(candidates[0], out_path)
        return {
            "id": shortcode,
            "title": f"Instagram {shortcode}",
            "extractor": "Instaloader",
            "webpage_url": url,
        }


def probe_instagram(url: str, primary_cookies: str | None, instagram_cookies: str | None) -> dict:
    """Probe Instagram in fallback order without downloading media."""
    errors: list[str] = []
    for label, cookies in (
        ("yt-dlp الأساسي", primary_cookies),
        ("yt-dlp مع INSTAGRAM_COC", instagram_cookies),
    ):
        try:
            info = _run_ytdlp(url, None, cookies)
            if info:
                print(f"[INSTAGRAM][PROBE] OK: {label}", flush=True)
                return info
        except Exception as exc:
            errors.append(f"{label}: {exc}")
            print(f"[INSTAGRAM][PROBE] FAIL: {label}: {exc}", flush=True)
    try:
        info = _run_instaloader(url, None)
        print("[INSTAGRAM][PROBE] OK: Instaloader", flush=True)
        return info
    except Exception as exc:
        errors.append(f"Instaloader: {exc}")
        raise RuntimeError("تعذر الوصول إلى Instagram بكل المحاولات: " + " | ".join(errors)) from exc


def download_instagram(
    url: str,
    out_path: str,
    primary_cookies: str | None,
    instagram_cookies: str | None,
) -> dict:
    """Download Instagram media using the configured three-step fallback."""
    errors: list[str] = []
    for label, cookies in (
        ("yt-dlp الأساسي", primary_cookies),
        ("yt-dlp مع INSTAGRAM_COC", instagram_cookies),
    ):
        try:
            info = _run_ytdlp(url, out_path, cookies)
            if Path(out_path).is_file():
                print(f"[INSTAGRAM][DOWNLOAD] OK: {label}", flush=True)
                return info
            raise FileNotFoundError("لم ينتج yt-dlp ملف الفيديو المتوقع")
        except Exception as exc:
            errors.append(f"{label}: {exc}")
            print(f"[INSTAGRAM][DOWNLOAD] FAIL: {label}: {exc}", flush=True)
    try:
        info = _run_instaloader(url, out_path)
        print("[INSTAGRAM][DOWNLOAD] OK: Instaloader", flush=True)
        return info
    except Exception as exc:
        errors.append(f"Instaloader: {exc}")
        raise RuntimeError("تعذر تنزيل Instagram بكل المحاولات: " + " | ".join(errors)) from exc
