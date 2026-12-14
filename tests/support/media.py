"""Independent FFmpeg helpers for tests: binary discovery, fixture videos and oracles.

Nothing here imports the application. The oracles must stay independent of the code
under test, or a bug in the app could hide itself by also breaking the check.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EXE = ".exe" if sys.platform == "win32" else ""

FPS = 25
GOP = 50  # keyframe every 2 s at 25 fps
DURATION = 10.0
SIZE = (320, 240)


@dataclass(frozen=True)
class Tools:
    ffmpeg: Path
    ffprobe: Path

    @property
    def directory(self) -> Path:
        return self.ffmpeg.parent


def _pair_in(directory: Path) -> Tools | None:
    ffmpeg, ffprobe = directory / f"ffmpeg{EXE}", directory / f"ffprobe{EXE}"
    if ffmpeg.is_file() and ffprobe.is_file():
        return Tools(ffmpeg, ffprobe)
    return None


@cache
def find_tools() -> Tools | None:
    """CLIPPER_FFMPEG_DIR, then vendor/ffmpeg/bin, then the repo root, then PATH."""
    candidates: list[Path] = []
    if env := os.environ.get("CLIPPER_FFMPEG_DIR"):
        candidates += [Path(env), Path(env) / "bin"]
    candidates += [REPO_ROOT / "vendor" / "ffmpeg" / "bin", REPO_ROOT]
    for directory in candidates:
        if tools := _pair_in(directory):
            return tools
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ffmpeg and ffprobe:
        return Tools(Path(ffmpeg), Path(ffprobe))
    return None


def run(argv: list[str | Path], timeout: float = 120) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(a) for a in argv],
        capture_output=True,
        timeout=timeout,
        check=True,
        stdin=subprocess.DEVNULL,
    )


@cache
def encoders(ffmpeg: Path) -> frozenset[str]:
    out = run([ffmpeg, "-hide_banner", "-encoders"]).stdout.decode("utf-8", "replace")
    names = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 6 and parts[0][0] in "VAS":
            names.add(parts[1])
    return frozenset(names)


# ---------------------------------------------------------------------------- fixtures


SINE = "sine=frequency=440:sample_rate=48000"


@dataclass(frozen=True)
class Recipe:
    """A deterministic synthetic video: testsrc2 picture (every frame differs) + sine tone,
    or the recipe's own audio."""

    name: str
    container: str  # file extension without dot
    video_codec: str  # codec_name ffprobe reports
    encode_args: tuple[str, ...]
    needs: tuple[str, ...]  # encoders required
    duration: float = DURATION
    size: tuple[int, int] = SIZE
    audio: str = SINE

    def argv(self, ffmpeg: Path, out: Path) -> list[str | Path]:
        w, h = self.size
        return [
            ffmpeg, "-hide_banner", "-v", "error", "-nostdin", "-y",
            "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate={FPS}",
            "-f", "lavfi", "-i", self.audio,
            "-t", f"{self.duration}", *self.encode_args, "-shortest", out,
        ]  # fmt: skip

    @property
    def key(self) -> str:
        parts = [self.name, self.container, self.encode_args, self.duration, self.size]
        if self.audio != SINE:
            parts.append(self.audio)
        blob = json.dumps(parts)
        return hashlib.sha256(blob.encode()).hexdigest()[:12]


_KEYINT = ("-g", str(GOP), "-keyint_min", str(GOP), "-sc_threshold", "0")

RECIPES: dict[str, Recipe] = {
    "mp4": Recipe(
        "mp4", "mp4", "h264",
        ("-c:v", "libx264", *_KEYINT, "-pix_fmt", "yuv420p", "-c:a", "aac"),
        ("libx264", "aac"),
    ),
    "mkv": Recipe(
        "mkv", "mkv", "hevc",
        ("-c:v", "libx265",
         "-x265-params", f"keyint={GOP}:min-keyint={GOP}:scenecut=0:log-level=error",
         "-pix_fmt", "yuv420p", "-c:a", "aac"),
        ("libx265", "aac"),
    ),
    "webm": Recipe(
        "webm", "webm", "vp9",
        ("-c:v", "libvpx-vp9", "-g", str(GOP), "-keyint_min", str(GOP), "-deadline", "realtime",
         "-cpu-used", "8", "-c:a", "libopus"),
        ("libvpx-vp9", "libopus"),
    ),
    "avi": Recipe(
        "avi", "avi", "mpeg4",
        ("-c:v", "mpeg4", "-g", str(GOP), "-q:v", "4", "-c:a", "libmp3lame"),
        ("mpeg4", "libmp3lame"),
    ),
    # 161x121, which yuv420p H.264 can't encode without the even-size crop. testsrc2
    # rounds odd sizes down, so crop after switching to a format without chroma subsampling.
    "odd": Recipe(
        "odd", "mkv", "ffv1",
        ("-vf", "format=yuv444p,crop=161:121", "-c:v", "ffv1", *_KEYINT, "-c:a", "aac"),
        ("ffv1", "aac"),
        duration=4.0,
        size=(162, 122),
    ),
    # Long enough that an Accurate cut with a slow preset is still running when cancelled.
    "long": Recipe(
        "long", "mp4", "h264",
        ("-c:v", "libx264", "-preset", "ultrafast", *_KEYINT, "-pix_fmt", "yuv420p", "-c:a", "aac"),
        ("libx264", "aac"),
        duration=60.0,
        size=(1280, 720),
    ),
    # Sound at 0-2 s and 4-6 s, silence at 2-4 s: where the waveform must be flat.
    "gaps": Recipe(
        "gaps", "mp4", "h264",
        ("-c:v", "libx264", "-preset", "ultrafast", *_KEYINT, "-pix_fmt", "yuv420p", "-c:a", "aac"),
        ("libx264", "aac"),
        duration=6.0,
        audio="aevalsrc=exprs='if(between(t,2,4),0,0.8*sin(2*PI*440*t))':sample_rate=48000",
    ),
    "noaudio": Recipe(
        "noaudio", "mp4", "h264",
        ("-c:v", "libx264", "-preset", "ultrafast", *_KEYINT, "-pix_fmt", "yuv420p", "-an"),
        ("libx264",),
        duration=2.0,
    ),
}  # fmt: skip


def generate(recipe: Recipe, tools: Tools, cache_dir: Path) -> Path:
    out = cache_dir / f"{recipe.name}-{recipe.key}.{recipe.container}"
    if not out.exists():
        tmp = out.with_name(f"partial-{out.name}")
        run(recipe.argv(tools.ffmpeg, tmp), timeout=300)
        os.replace(tmp, out)
    return out


def truncate_copy(source: Path, dest: Path, fraction: float = 0.3) -> Path:
    """A broken file: an MP4 cut short loses its trailing 'moov' atom, so ffmpeg rejects it."""
    data = source.read_bytes()
    dest.write_bytes(data[: int(len(data) * fraction)])
    return dest


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ----------------------------------------------------------------------------- oracles


def probe_json(tools: Tools, path: Path) -> dict:
    out = run(
        [
            tools.ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            path,
        ]
    )
    return json.loads(out.stdout.decode("utf-8"))


def video_stream(tools: Tools, path: Path) -> dict:
    return next(s for s in probe_json(tools, path)["streams"] if s["codec_type"] == "video")


def count_video_frames(tools: Tools, path: Path) -> int:
    out = run([
        tools.ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames",
        "-show_entries", "stream=nb_read_frames", "-of", "default=nokey=1:noprint_wrappers=1", path,
    ])  # fmt: skip
    return int(out.stdout.decode().strip())


def keyframes_by_decoding(tools: Tools, path: Path) -> list[float]:
    """Keyframe times as the decoder reports them, an independent route from the app's packet scan.

    Decodes every frame on purpose: `-skip_frame nokey` is ignored by the VP9 decoder.
    """
    out = run([
        tools.ffprobe, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "frame=key_frame,pts_time", "-of", "csv=p=0", path,
    ])  # fmt: skip
    times = []
    for line in out.stdout.decode().splitlines():
        key, _, rest = line.strip().partition(",")
        pts = rest.split(",")[0].strip()
        if key == "1" and pts not in ("", "N/A"):
            times.append(float(pts))
    return sorted(times)


def grab_frame(tools: Tools, path: Path, at: float | None = None) -> bytes:
    """One frame as 64x48 grayscale bytes; ``at`` seeks accurately (decode-seek)."""
    argv: list[str | Path] = [tools.ffmpeg, "-v", "error", "-nostdin"]
    if at is not None:
        argv += ["-ss", f"{at:.3f}"]
    argv += [
        "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "64x48", "-",
    ]  # fmt: skip
    return run(argv).stdout


def _mse(a: bytes, b: bytes) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) / len(a)


def matching_source_time(
    tools: Tools, output: Path, source: Path, around: float, span: float = 0.6
) -> float:
    """Time of the source frame that the output's first frame shows.

    Compares the output's first frame with every source frame within ``span`` seconds of
    ``around``. testsrc2 changes visibly every frame, so the right frame has an MSE near
    0 and its neighbours are around 100 (measured with FFmpeg 8.1).
    """
    first = grab_frame(tools, output)
    lo = max(0, round((around - span) * FPS))
    hi = round((around + span) * FPS)
    window = run([
        tools.ffmpeg, "-v", "error", "-nostdin", "-ss", f"{lo / FPS:.3f}", "-i", source,
        "-frames:v", str(hi - lo + 1), "-f", "rawvideo", "-pix_fmt", "gray", "-s", "64x48", "-",
    ]).stdout  # fmt: skip
    size = len(first)
    frames = [window[i : i + size] for i in range(0, len(window) - size + 1, size)]
    assert frames, f"could not decode source frames near {around}s"
    scored = sorted((_mse(first, frame), (lo + i) / FPS) for i, frame in enumerate(frames))
    best_mse, best_t = scored[0]
    assert best_mse < 25, f"no source frame near {around}s matches the output's first frame"
    return best_t
