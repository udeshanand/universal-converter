import json
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional

from settings import Settings, get_settings

_AUDIO_EXTENSIONS = frozenset({"mp3", "wav", "ogg", "flac", "aac", "m4a"})


@lru_cache(maxsize=1)
def find_ffmpeg() -> Optional[str]:
    """Locate ffmpeg executable on PATH or common WinGet location."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    winget_glob = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    if winget_glob.exists():
        for candidate in winget_glob.rglob("ffmpeg.exe"):
            return str(candidate)
    return None


@lru_cache(maxsize=1)
def find_ffprobe() -> Optional[str]:
    """Locate ffprobe executable alongside ffmpeg or on PATH."""
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        probe = Path(ffmpeg).with_name("ffprobe.exe" if ffmpeg.lower().endswith(".exe") else "ffprobe")
        if probe.exists():
            return str(probe)
    return None


def _probe_duration_seconds(input_path: Path) -> Optional[float]:
    ffprobe = find_ffprobe()
    if not ffprobe:
        return None
    cmd = [
        ffprobe,
        "-v", "error",
        "-protocol_whitelist", "file",
        "-show_entries", "format=duration",
        "-of", "json",
        str(input_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout or "{}")
        dur = data.get("format", {}).get("duration")
        return float(dur) if dur is not None else None
    except Exception:
        return None


def convert_media(
    input_path: Path,
    target_ext: str,
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
    settings: Optional[Settings] = None,
) -> Path:
    """Convert audio and video files using ffmpeg with strict timeouts and protocol allowlists."""
    cfg = settings or get_settings()
    ffmpeg_bin = find_ffmpeg()
    if not ffmpeg_bin:
        raise RuntimeError("Media engine is unavailable on this server.")

    src_ext = input_path.suffix.lower().lstrip(".")
    target_ext = target_ext.lower().lstrip(".")
    is_audio_only = src_ext in _AUDIO_EXTENSIONS and target_ext in _AUDIO_EXTENSIONS

    if not is_audio_only and not cfg.enable_heavy_media:
        raise ValueError("Video conversion is disabled in this server profile.")

    max_dur = cfg.max_audio_duration_seconds if is_audio_only else cfg.max_video_duration_seconds
    if max_dur <= 0:
        raise ValueError("Media conversion is disabled in this server profile.")

    duration = _probe_duration_seconds(input_path)
    if duration is not None and duration > max_dur:
        raise ValueError(f"Media duration ({duration:.1f}s) exceeds the {max_dur}s limit.")

    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-y",
        "-protocol_whitelist", "file,pipe",
        "-t", str(max_dur),
        "-i", str(input_path),
    ]

    if cfg.app_profile == "render_free":
        cmd += ["-threads", "1"]

    if target_ext == "gif":
        cmd += ["-vf", "fps=12,scale=640:-1:flags=lanczos", str(output_path)]
    elif target_ext in _AUDIO_EXTENSIONS:
        cmd += ["-vn"]
        if target_ext == "mp3":
            cmd += ["-codec:a", "libmp3lame", "-qscale:a", "2"]
        elif target_ext in ("aac", "m4a"):
            cmd += ["-codec:a", "aac", "-b:a", "192k"]
        cmd.append(str(output_path))
    else:
        cmd.append(str(output_path))

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=cfg.job_deadline_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError("Media conversion timed out.") from exc

    if proc.returncode != 0:
        raise ValueError("Media file could not be decoded or converted.")

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("Media conversion produced no output.")

    return output_path
