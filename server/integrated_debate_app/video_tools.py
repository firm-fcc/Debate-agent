from __future__ import annotations

import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path


KNOWN_FFMPEG_PATHS = [
    Path(r"C:\Program Files (x86)\Lenovo\LegionZone\2.0.23.3251\SEGamingAI\services\editor\ffmpeg.exe"),
    Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
    Path(r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"),
]


@lru_cache(maxsize=1)
def locate_ffmpeg() -> Path | None:
    env_path = os.environ.get("FFMPEG_PATH", "").strip()
    if env_path:
        candidate = Path(env_path)
        if candidate.exists():
            return candidate.resolve()

    discovered = shutil.which("ffmpeg")
    if discovered:
        return Path(discovered).resolve()

    for candidate in KNOWN_FFMPEG_PATHS:
        if candidate.exists():
            return candidate.resolve()

    legion_root = Path(r"C:\Program Files (x86)\Lenovo\LegionZone")
    if legion_root.exists():
        try:
            for candidate in legion_root.rglob("ffmpeg.exe"):
                if candidate.exists():
                    return candidate.resolve()
        except OSError:
            pass

    return None


def create_duration_matched_speaking_video(
    source_video_path: str | Path,
    output_path: str | Path,
    duration_sec: float,
) -> Path:
    ffmpeg_path = locate_ffmpeg()
    if ffmpeg_path is None:
        raise RuntimeError("ffmpeg not found. Set FFMPEG_PATH or install ffmpeg.")
    if duration_sec <= 0:
        raise ValueError("duration_sec must be positive.")

    source_path = Path(source_video_path).resolve()
    target_path = Path(output_path).resolve()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    base_args = [
        str(ffmpeg_path),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-stream_loop",
        "-1",
        "-i",
        str(source_path),
        "-t",
        f"{duration_sec:.3f}",
        "-an",
        "-map",
        "0:v:0",
        "-movflags",
        "+faststart",
    ]

    encoder_variants = [
        ["-c:v", "h264_mf"],
        ["-c:v", "mpeg4", "-q:v", "5"],
    ]
    failures: list[str] = []

    for encoder_args in encoder_variants:
        if target_path.exists():
            target_path.unlink()
        command = base_args + encoder_args + [str(target_path)]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(60, int(duration_sec * 2) + 30),
        )
        if result.returncode == 0 and target_path.exists():
            return target_path
        failures.append(f"{' '.join(encoder_args)} -> {result.stderr.strip() or result.stdout.strip() or 'unknown error'}")

    raise RuntimeError("Failed to render speaking video: " + " | ".join(failures))
