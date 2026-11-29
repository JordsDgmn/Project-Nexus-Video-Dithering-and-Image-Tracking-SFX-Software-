"""Build a bounded local cache of reduced-resolution video for preview playback."""

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import cv2

from nexus_video import ffmpeg_path


CACHE_LIMIT = 768 * 1024**2
PREVIEW_MAX_EDGE = 1440
PROXY_PATTERN = re.compile(r"nexus-preview-[a-f0-9]{24}\.mp4\Z")


def runtime_folder():
    if getattr(sys, "frozen", False):
        folder = Path(sys.executable).resolve().parent
        return folder.parent if folder.name.lower() == "release" else folder
    return Path(__file__).resolve().parent / ".nexus-runtime"


@dataclass(frozen=True)
class PreviewMedia:
    width: int
    height: int
    frames: int
    fps: float

    @property
    def heavy(self):
        return max(self.width, self.height) > 1920 or self.width*self.height > 2_400_000

    @property
    def size(self):
        return self.width, self.height

    @property
    def proxy_size(self):
        scale = min(1., PREVIEW_MAX_EDGE / max(self.size))
        return tuple(max(2, round(side*scale/2)*2) for side in self.size)


class ProxyCancelled(Exception):
    pass


def open_decoder(path):
    # A few FFmpeg lanes keep short forward reads inexpensive on Windows.
    if hasattr(cv2, "CAP_PROP_N_THREADS"):
        capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 4])
        if capture.isOpened():
            return capture
        capture.release()
    return cv2.VideoCapture(str(path))


def file_key(source, info):
    stat = source.stat()
    identity = f"nexus-proxy-v1\n{source.resolve()}\n{stat.st_size}\n{stat.st_mtime_ns}\n{info}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]


def verify_proxy(path, info):
    capture = open_decoder(path)
    try:
        size = tuple(round(capture.get(k)) for k in (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT))
        count = round(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = capture.get(cv2.CAP_PROP_FPS)
        if size != info.proxy_size or not count or info.frames and count != info.frames:
            return False
        if info.fps and not math.isclose(fps, info.fps, rel_tol=.003, abs_tol=.015):
            return False
        if not capture.read()[0]:
            return False
        if count > 1:
            capture.set(cv2.CAP_PROP_POS_FRAMES, count-1)
            return capture.read()[0]
        return True
    finally:
        capture.release()


def trim_cache(folder, keep):
    entries = []
    for path in folder.iterdir():
        if path == keep or not PROXY_PATTERN.fullmatch(path.name) or path.is_symlink():
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        entries.append((stat.st_mtime, stat.st_size, path))
    budget = CACHE_LIMIT - keep.stat().st_size
    for _, size, path in sorted(entries, reverse=True):
        if size <= budget:
            budget -= size
        else:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                # Another Nexus window may still have this cache entry open.
                pass


def create_proxy(source, output, info, cancelled, progress):
    width, height = info.proxy_size
    with TemporaryDirectory(prefix=".building-", dir=output.parent) as stage:
        workspace = Path(stage)
        video = workspace / "preview.mp4"
        status = workspace / "progress.txt"
        errors = workspace / "error.txt"
        command = [
            ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror", "-n",
            "-threads", "4", "-i", str(source), "-map", "0:v:0", "-an", "-sn", "-dn",
            "-filter_threads", "2", "-vf", f"scale={width}:{height}:flags=fast_bilinear,setsar=1",
            "-fps_mode", "passthrough", "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast",
            "-crf", "19", "-g", "8", "-keyint_min", "8", "-sc_threshold", "0", "-pix_fmt", "yuv420p",
            "-stats_period", "0.25", "-progress", str(status), str(video),
        ]
        with errors.open("wb") as log:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                while process.poll() is None:
                    if cancelled():
                        raise ProxyCancelled
                    if status.is_file():
                        with status.open("rb") as stream:
                            stream.seek(max(0, status.stat().st_size-4096))
                            matches = re.findall(rb"(?:^|\n)frame=(\d+)", stream.read(4096))
                        if matches:
                            progress(int(matches[-1]), info.frames)
                    try:
                        process.wait(timeout=.16)
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        if cancelled():
            raise ProxyCancelled
        if process.returncode:
            detail = errors.read_text(encoding="utf-8", errors="replace").strip()[:1000]
            raise ValueError(detail or "Could not build the preview copy.")
        if not verify_proxy(video, info):
            raise ValueError("The preview copy did not match the original video.")
        try:
            video.rename(output)
        except FileExistsError:
            if not verify_proxy(output, info):
                raise
    trim_cache(output.parent, output)


def ensure_proxy(source, info, cancelled, progress, folder=None):
    folder = folder if folder is not None else runtime_folder() / "preview-cache"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"nexus-preview-{file_key(source, info)}.mp4"
    if path.exists():
        if verify_proxy(path, info):
            try:
                path.touch()
            except OSError:
                pass
            return path, True
        path.unlink()
    create_proxy(source, path, info, cancelled, progress)
    return path, False
