import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional


AUDIO_EXTENSIONS = {"mp3", "wav", "ogg", "flac", "aac", "m4a", "wma"}
VIDEO_EXTENSIONS = {"mp4", "webm", "mkv", "avi", "mov", "flv", "wmv"}
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS

AUDIO_TARGETS = ["mp3", "wav", "ogg", "flac", "aac", "m4a"]
VIDEO_TARGETS = ["mp4", "webm", "mkv", "avi", "mov", "gif", "mp3", "wav"]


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


def convert_media(
    input_path: Path,
    target_ext: str,
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
) -> Path:
    """Convert audio and video files using ffmpeg."""
    ffmpeg_bin = find_ffmpeg()
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg is not installed or not found on PATH.")

    target_ext = target_ext.lower().lstrip(".")
    cmd = [ffmpeg_bin, "-y", "-i", str(input_path)]

    if target_ext == "gif":
        cmd += ["-vf", "fps=12,scale=640:-1:flags=lanczos", str(output_path)]
    elif target_ext in ("mp3", "wav", "ogg", "flac", "aac", "m4a"):
        cmd += ["-vn"]
        if target_ext == "mp3":
            cmd += ["-codec:a", "libmp3lame", "-qscale:a", "2"]
        elif target_ext == "aac":
            cmd += ["-codec:a", "aac", "-b:a", "192k"]
        elif target_ext == "m4a":
            cmd += ["-codec:a", "aac", "-b:a", "192k"]
        cmd.append(str(output_path))
    else:
        cmd.append(str(output_path))

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg conversion failed: {proc.stderr[-500:]}")

    return output_path
