from pathlib import Path
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import instagram_fallback


def test_download_uses_instagram_cookie_as_second_attempt():
    calls = []
    info = {"title": "ok"}

    def fake_ytdlp(url, out_path, cookies):
        calls.append(cookies)
        if len(calls) == 1:
            raise RuntimeError("primary failed")
        Path(out_path).write_bytes(b"video")
        return info

    out_path = "/tmp/instagram-fallback-test.mp4"
    with patch.object(instagram_fallback, "_run_ytdlp", side_effect=fake_ytdlp), \
            patch.object(instagram_fallback, "_run_instaloader") as loader:
        result = instagram_fallback.download_instagram(
            "https://www.instagram.com/reel/abc/",
            out_path,
            "youtube-cookie",
            "instagram-cookie",
        )

    assert result == info
    assert calls == ["youtube-cookie", "instagram-cookie"]
    loader.assert_not_called()
    Path(out_path).unlink(missing_ok=True)


def test_download_uses_instaloader_only_after_both_ytdlp_attempts():
    calls = []

    def fake_ytdlp(url, out_path, cookies):
        calls.append(cookies)
        raise RuntimeError("failed")

    def fake_instaloader(url, out_path):
        Path(out_path).write_bytes(b"video")
        return {"extractor": "Instaloader"}

    out_path = "/tmp/instagram-fallback-test.mp4"
    with patch.object(instagram_fallback, "_run_ytdlp", side_effect=fake_ytdlp), \
            patch.object(instagram_fallback, "_run_instaloader", side_effect=fake_instaloader):
        result = instagram_fallback.download_instagram(
            "https://www.instagram.com/reel/abc/",
            out_path,
            "youtube-cookie",
            "instagram-cookie",
        )

    assert result["extractor"] == "Instaloader"
    assert calls == ["youtube-cookie", "instagram-cookie"]
    Path(out_path).unlink(missing_ok=True)


def test_instagram_url_detection():
    assert instagram_fallback.is_instagram_url("https://www.instagram.com/reel/abc/")
    assert not instagram_fallback.is_instagram_url("https://youtu.be/abc")
