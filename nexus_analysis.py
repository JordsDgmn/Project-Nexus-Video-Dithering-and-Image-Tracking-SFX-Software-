"""Analyze local footage before rendering and cache reliable frame-to-frame motion."""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from preview_proxy import file_key, open_decoder, runtime_folder


GRID = (12, 8)
EDGE = 224
FLOW = (.5, 3, 17, 3, 5, 1.15, 0)


class AnalysisCancelled(Exception):
    pass


def requested(look, subjects=()):
    return look is not None and (look.temporal.analyze or any(layer.look.temporal.analyze for layer in subjects))


@dataclass(frozen=True)
class FootageGuide:
    steps: np.ndarray
    cuts: np.ndarray

    def cut_at(self, index):
        return 0 < index < len(self.cuts) and bool(self.cuts[index])

    def prior(self, index, size):
        if not 0 < index < len(self.steps) or self.cut_at(index):
            return None
        source = self.steps[index].astype(np.float32)
        field = cv2.resize(source, size, interpolation=cv2.INTER_LINEAR)
        return field[:, :, :2]*np.float32(size), field[:, :, 2]

    def predict(self, index, points, size):
        if not 0 < index < len(self.steps) or self.cut_at(index):
            return points
        samples = np.asarray(points, dtype=np.float32).reshape(-1, 2)
        norm = samples / size
        x, y = np.clip(np.rint(norm*GRID-.5), (0, 0), np.int32(GRID)-1).astype(int).T
        motion = self.steps[index, y, x].astype(np.float32)
        displaced = samples-motion[:, :2]*np.float32(size)*motion[:, 2:3]
        return displaced.reshape(points.shape)


def analyze(source, cancelled, progress):
    capture = open_decoder(source)
    previous = previous_color = coordinates = None
    steps = []
    cuts = []
    try:
        if not capture.isOpened():
            raise ValueError("Could not open the source for footage analysis.")
        total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        progress(0, total)
        while True:
            if cancelled():
                raise AnalysisCancelled
            ok, frame = capture.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            ratio = min(1., EDGE/max(w, h))
            size = max(8, round(w*ratio)), max(8, round(h*ratio))
            color = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(color, cv2.COLOR_BGR2GRAY)
            field = np.zeros((GRID[1], GRID[0], 3), np.float32)
            cut = False
            if previous is not None and gray.shape == previous.shape:
                difference = cv2.absdiff(color, previous_color).max(axis=2)
                cut = difference.mean() > 48 and np.mean(difference > 37) > .57
                if not cut and np.any(difference):
                    back = cv2.calcOpticalFlowFarneback(gray, previous, None, *FLOW)
                    forward = cv2.calcOpticalFlowFarneback(previous, gray, None, *FLOW)
                    x, y = coordinates
                    mx, my = x+back[:, :, 0], y+back[:, :, 1]
                    round_trip = cv2.remap(forward, mx, my, cv2.INTER_LINEAR) + back
                    error = np.linalg.norm(round_trip, axis=2)
                    aligned = cv2.remap(previous, mx, my, cv2.INTER_LINEAR)
                    mismatch = cv2.absdiff(gray, aligned)
                    confidence = np.maximum(0., 1-error*.56)*np.maximum(0., 1-mismatch/35)
                    confidence *= (mx >= 0) & (mx < size[0]-1) & (my >= 0) & (my < size[1]-1)
                    pooled = cv2.resize(confidence.astype(np.float32), GRID, interpolation=cv2.INTER_AREA)
                    weighted = cv2.resize(back*confidence[:, :, None].astype(np.float32), GRID,
                                          interpolation=cv2.INTER_AREA)
                    field[:, :, :2] = weighted/np.maximum(.01, pooled[:, :, None])/np.float32(size)
                    field[:, :, 2] = pooled
            else:
                cut = previous is not None
                y, x = np.indices(gray.shape, dtype=np.float32)
                coordinates = x, y
            previous, previous_color = gray, color
            cuts.append(cut)
            steps.append(field.astype(np.float16))
            if len(steps) % 12 == 0:
                progress(len(steps), total)
        if not steps:
            raise ValueError("No frames were decoded during footage analysis.")
        progress(len(steps), total)
        return FootageGuide(np.asarray(steps), np.asarray(cuts, dtype=bool))
    finally:
        capture.release()


def ensure_analysis(source, cancelled, progress):
    folder = runtime_folder() / "footage-analysis"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (file_key(Path(source), "motion-v1") + ".npz")
    if path.is_file():
        try:
            with np.load(path, allow_pickle=False) as data:
                steps, cuts = data["steps"], data["cuts"]
                if steps.shape == (len(cuts), GRID[1], GRID[0], 3) and len(cuts):
                    return FootageGuide(steps, cuts), True
        except (OSError, ValueError, KeyError):
            pass
    guide = analyze(source, cancelled, progress)
    if cancelled():
        raise AnalysisCancelled
    with TemporaryDirectory(prefix=".scanning-", dir=folder) as stage:
        temporary = Path(stage) / "motion.npz"
        np.savez_compressed(temporary, steps=guide.steps, cuts=guide.cuts)
        temporary.replace(path)
    # Keep the newest recent analyses and reuse them across preview and export.
    entries = sorted(folder.glob("*.npz"), key=lambda item: item.stat().st_mtime, reverse=True)
    for item in entries[12:]:
        if item != path:
            try:
                item.unlink(missing_ok=True)
            except OSError:
                pass
    return guide, False
