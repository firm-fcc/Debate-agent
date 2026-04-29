from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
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


@lru_cache(maxsize=1)
def locate_ffprobe() -> Path | None:
    ffmpeg_path = locate_ffmpeg()
    if ffmpeg_path is not None:
        probe_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
        sibling = ffmpeg_path.with_name(probe_name)
        if sibling.exists():
            return sibling.resolve()

    discovered = shutil.which("ffprobe")
    if discovered:
        return Path(discovered).resolve()

    for candidate in KNOWN_FFMPEG_PATHS:
        probe_candidate = candidate.with_name("ffprobe.exe")
        if probe_candidate.exists():
            return probe_candidate.resolve()

    legion_root = Path(r"C:\Program Files (x86)\Lenovo\LegionZone")
    if legion_root.exists():
        try:
            for candidate in legion_root.rglob("ffprobe.exe"):
                if candidate.exists():
                    return candidate.resolve()
        except OSError:
            pass

    return None


def _run_command(command: list[str], timeout_sec: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_sec,
    )


def _probe_video_duration(source_path: Path) -> float | None:
    ffprobe_path = locate_ffprobe()
    if ffprobe_path is not None:
        command = [
            str(ffprobe_path),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(source_path),
        ]
        result = _run_command(command, timeout_sec=20)
        if result.returncode == 0:
            try:
                duration = float(result.stdout.strip())
            except ValueError:
                duration = None
            if duration and duration > 0:
                return duration

    ffmpeg_path = locate_ffmpeg()
    if ffmpeg_path is None:
        return None

    fallback_command = [
        str(ffmpeg_path),
        "-hide_banner",
        "-i",
        str(source_path),
    ]
    fallback_result = _run_command(fallback_command, timeout_sec=20)
    text = f"{fallback_result.stderr}\n{fallback_result.stdout}"
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if not match:
        return None

    hours = int(match.group(1))
    minutes = int(match.group(2))
    seconds = float(match.group(3))
    duration = hours * 3600 + minutes * 60 + seconds
    return duration if duration > 0 else None


def _format_failure(label: str, result: subprocess.CompletedProcess[str]) -> str:
    details = result.stderr.strip() or result.stdout.strip() or "unknown error"
    return f"{label} -> {details}"


def probe_video_codec_name(source_path: str | Path) -> str | None:
    source_path = Path(source_path).resolve()
    ffprobe_path = locate_ffprobe()
    if ffprobe_path is not None:
        command = [
            str(ffprobe_path),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(source_path),
        ]
        result = _run_command(command, timeout_sec=20)
        if result.returncode == 0:
            codec_name = result.stdout.strip().lower()
            if codec_name:
                return codec_name

    ffmpeg_path = locate_ffmpeg()
    if ffmpeg_path is None:
        return None

    result = _run_command(
        [
            str(ffmpeg_path),
            "-hide_banner",
            "-i",
            str(source_path),
        ],
        timeout_sec=20,
    )
    text = f"{result.stderr}\n{result.stdout}"
    match = re.search(r"Video:\s*([A-Za-z0-9_]+)", text)
    if not match:
        return None
    return match.group(1).strip().lower()


def is_browser_compatible_video(source_path: str | Path) -> bool:
    codec_name = probe_video_codec_name(source_path)
    if not codec_name:
        return False
    return codec_name in {"h264", "mpeg4", "vp8", "vp9", "av1"}


def _ffmpeg_temp_root(anchor_path: Path) -> Path:
    candidate_roots: list[Path] = []
    for base in (anchor_path.parent, *anchor_path.parents):
        if str(base).isascii():
            candidate_roots.append(base / "debate_showcase_ffmpeg_temp")

    candidate_roots.append(Path(tempfile.gettempdir()) / "debate_showcase_ffmpeg_temp")

    for temp_root in candidate_roots:
        try:
            temp_root.mkdir(parents=True, exist_ok=True)
            return temp_root
        except OSError:
            continue

    raise RuntimeError("Could not create an ASCII-safe temporary directory for ffmpeg.")


def _prepare_ffmpeg_source(source_path: Path, staging_dir: Path) -> Path:
    if str(source_path).isascii():
        return source_path

    staged_source_path = staging_dir / f"source{source_path.suffix.lower() or '.mp4'}"
    if staged_source_path.exists():
        staged_source_path.unlink()

    try:
        os.link(source_path, staged_source_path)
    except OSError:
        shutil.copy2(source_path, staged_source_path)

    return staged_source_path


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
    timeout_sec = max(60, int(duration_sec * 2) + 30)
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="clip_", dir=str(_ffmpeg_temp_root(target_path))) as temp_dir_str:
        temp_dir = Path(temp_dir_str)
        render_source_path = _prepare_ffmpeg_source(source_path, temp_dir)
        temp_output_path = temp_dir / f"output{target_path.suffix.lower() or '.mp4'}"
        source_duration_sec = _probe_video_duration(render_source_path)

        # Stream-copy is only reliable when the requested clip is within the source duration.
        if source_duration_sec is not None and duration_sec <= source_duration_sec + 0.05:
            copy_command = [
                str(ffmpeg_path),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(render_source_path),
                "-t",
                f"{duration_sec:.3f}",
                "-an",
                "-map",
                "0:v:0",
                "-c:v",
                "copy",
                "-movflags",
                "+faststart",
                str(temp_output_path),
            ]
            copy_result = _run_command(copy_command, timeout_sec=timeout_sec)
            if copy_result.returncode == 0 and temp_output_path.exists():
                if target_path.exists():
                    target_path.unlink()
                shutil.move(str(temp_output_path), str(target_path))
                return target_path
            failures.append(_format_failure("stream copy", copy_result))
            if temp_output_path.exists():
                temp_output_path.unlink()

        base_args = [
            str(ffmpeg_path),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
        ]
        if source_duration_sec is None or duration_sec > source_duration_sec + 0.05:
            base_args += ["-stream_loop", "-1"]
        base_args += [
            "-i",
            str(render_source_path),
            "-t",
            f"{duration_sec:.3f}",
            "-an",
            "-map",
            "0:v:0",
            "-movflags",
            "+faststart",
        ]

        encoder_variants = [
            [
                "-c:v",
                "h264_qsv",
                "-preset",
                "slower",
                "-profile:v",
                "high",
                "-look_ahead",
                "1",
                "-b:v",
                "2M",
                "-maxrate",
                "4M",
                "-bufsize",
                "4M",
            ],
            [
                "-c:v",
                "h264_mf",
                "-rate_control",
                "quality",
                "-quality",
                "100",
                "-scenario",
                "archive",
            ],
            [
                "-c:v",
                "h264_mf",
                "-rate_control",
                "pc_vbr",
                "-b:v",
                "2M",
                "-maxrate",
                "4M",
                "-bufsize",
                "4M",
            ],
            ["-c:v", "mpeg4", "-q:v", "2"],
        ]

        for encoder_args in encoder_variants:
            if temp_output_path.exists():
                temp_output_path.unlink()
            command = base_args + encoder_args + [str(temp_output_path)]
            result = _run_command(command, timeout_sec=timeout_sec)
            if result.returncode == 0 and temp_output_path.exists():
                if target_path.exists():
                    target_path.unlink()
                shutil.move(str(temp_output_path), str(target_path))
                return target_path
            failures.append(_format_failure(" ".join(encoder_args), result))

    raise RuntimeError("Failed to render speaking video: " + " | ".join(failures))
