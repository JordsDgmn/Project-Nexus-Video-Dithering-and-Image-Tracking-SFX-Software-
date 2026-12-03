"""Background clip inspection and seekable, single-decoder previews."""

from dataclasses import dataclass
import math
import traceback
from pathlib import Path
from queue import Queue
from threading import Condition, Thread
from time import perf_counter

import cv2
import numpy as np

from collage_art import CollageMedia
from crt_art import CRTFrames, history_frames
from creative_settings import CONTOURS, CRT, COLLAGE, ETHEREAL, SOFT_ASCII
from soft_ascii import SoftAsciiRenderer
from dots_effect import DOTS, DotsRenderer
from graphics_settings import needs_scene_tracks
from preview_proxy import PreviewMedia, ProxyCancelled, ensure_proxy, open_decoder
from scene_effects import SCENE_MODES, SceneTracker, paint_scene, transform_track, wants_body_matte
from nexus_finish import finish_frame
from nexus_analysis import AnalysisCancelled, ensure_analysis, requested as wants_analysis
from nexus_isolation import MATTING_PREROLL, PersonMatte, finish_isolation
from subject_layers import SubjectEffects, SubjectLayer, scale_box, tracked_subjects
from studio_effects import Effect, box_corners, surface_frames
from track import tracked_frames
from tracked_dither import apply_global_dither
from nexus_temporal import PREROLL, make_continuity


AUTO_EDGES = (960, 800, 640, 520, 420)
PREVIEW_QUALITY = {"Auto": AUTO_EDGES[0], "Performance": 520, "Balanced": 820, "High": 1440}


@dataclass(frozen=True)
class Clip:
    path: Path
    width: int
    height: int
    fps: float
    frames: int
    codec: str
    size: int
    backend: str
    bitrate: float
    pixel_format: str
    aspect: tuple
    rotation: float


@dataclass(frozen=True)
class PreviewSpec:
    path: Path
    look: object = None
    selection: tuple = None
    planar: bool = False
    edge: int = 820
    media: PreviewMedia | None = None
    use_proxy: bool = True
    fast_tracking: bool = True
    subjects: tuple[SubjectLayer, ...] = ()


class AdaptivePreview:
    def __init__(self):
        self.level = self.slow = self.fast = 0

    @property
    def edge(self):
        return AUTO_EDGES[self.level]

    def observe(self, latency, fps):
        budget = 1 / min(60, max(12, fps))
        self.slow = self.slow + 1 if latency > .96 * budget else 0
        self.fast = self.fast + 1 if latency < .56 * budget else 0
        if self.slow >= 3 and self.level < len(AUTO_EDGES) - 1:
            self.level += 1
            self.slow = self.fast = 0
        elif self.fast >= 45 and self.level:
            self.level -= 1
            self.slow = self.fast = 0


class FrameTiming:
    def __init__(self, phase=None):
        self.phase = phase
        self.stages = {}
        self.frames = self.seeks = 0

    def run(self, name, operation, *args):
        start = perf_counter()
        if self.phase is not None:
            self.phase(name)
        try:
            return operation(*args)
        finally:
            self.stages[name] = self.stages.get(name, 0.) + (perf_counter() - start) * 1000


class Superseded(Exception):
    pass


def fourcc(code):
    value = int(code)
    return "".join(chr((value >> (8 * shift)) & 255) for shift in range(4)
                   if 32 <= ((value >> (8 * shift)) & 255) < 127) or "Unknown"


def clip_info(path, capture, frame):
    rate = capture.get(cv2.CAP_PROP_FPS)
    count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
    codec = fourcc(capture.get(cv2.CAP_PROP_FOURCC))
    pixel_format = fourcc(capture.get(cv2.CAP_PROP_CODEC_PIXEL_FORMAT))
    aspect = (int(capture.get(cv2.CAP_PROP_SAR_NUM)), int(capture.get(cv2.CAP_PROP_SAR_DEN)))
    return Clip(path, frame.shape[1], frame.shape[0],
                rate if math.isfinite(rate) and rate > 0 else 0.0,
                int(count) if math.isfinite(count) and count > 0 else 0,
                codec, path.stat().st_size, capture.getBackendName(),
                capture.get(cv2.CAP_PROP_BITRATE), pixel_format, aspect,
                capture.get(cv2.CAP_PROP_ORIENTATION_META))


def inspect_clip(path):
    capture = open_decoder(path)
    try:
        ok, frame = capture.read()
        if not ok:
            raise ValueError("Could not decode the first frame of this video.")
        return clip_info(path, capture, frame), frame
    finally:
        capture.release()


def preview_size(frame, edge):
    height, width = frame.shape[:2]
    if max(width, height) <= edge:
        return frame
    scale = edge / max(width, height)
    return cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))),
                      interpolation=cv2.INTER_AREA)


class Stream:
    def __init__(self, spec, decode_path=None, guide=None):
        self.spec = spec
        self.guide = guide
        self.decode_path = decode_path if decode_path is not None else spec.path
        self.media = CollageMedia()
        self.capture = open_decoder(self.decode_path)
        if not self.capture.isOpened():
            self.close()
            raise ValueError("Could not open this clip for preview.")
        self.index = -1
        self.last = None
        self.fps = (spec.media.fps if spec.media is not None else 0) or self.capture.get(cv2.CAP_PROP_FPS) or 30
        self.auto = spec.look is not None and spec.look.mode in SCENE_MODES
        self.track = self.auto and needs_scene_tracks(spec.look)
        self.dots = DotsRenderer(spec.look.dots) if spec.look is not None and spec.look.mode == DOTS else None
        self.manual = (spec.look is not None and self.dots is None
                       and not self.auto and (spec.selection is not None or bool(spec.subjects)))
        self.tracker = self.iterator = self.effect = None
        self.subject_effects = SubjectEffects(spec.subjects) if spec.subjects else None
        self.original = self.raw = self.region = None
        self.tracks = ()
        self.track_size = None
        self.soft_ascii = None
        self.crt = CRTFrames(history_frames(spec.look.crt, self.fps)) if spec.look is not None and spec.look.mode == CRT else None
        self.continuity = make_continuity(spec.look, spec.subjects, guide)
        self.matte = PersonMatte(320) if spec.look is not None and spec.look.isolation.active else None

    def proxy_factors(self):
        if self.decode_path == self.spec.path or self.spec.media is None:
            return 1., 1.
        return (self.capture.get(cv2.CAP_PROP_FRAME_WIDTH) / self.spec.media.width,
                self.capture.get(cv2.CAP_PROP_FRAME_HEIGHT) / self.spec.media.height)

    def mapped_selection(self):
        selection = self.spec.selection
        fx, fy = self.proxy_factors()
        if (fx, fy) == (1., 1.):
            return selection
        if self.spec.planar:
            return tuple((x*fx, y*fy) for x, y in selection)
        x, y, w, h = selection
        left, top = round(x*fx), round(y*fy)
        return left, top, max(1, round((x+w)*fx)-left), max(1, round((y+h)*fy)-top)

    def retune(self, spec):
        previous = self.spec
        old, new = previous.look, spec.look
        if previous.path != spec.path or (old is None) != (new is None):
            return False
        if new is not None:
            if old.isolation.active != new.isolation.active:
                return False
            if old.temporal != new.temporal:
                return False
            if new.mode == CRT and (old.crt.mask_key() != new.crt.mask_key()
                                    or old.crt.trail_duration != new.crt.trail_duration):
                return False
            if self.continuity is not None:
                if old.mode != new.mode or wants_body_matte(old) != wants_body_matte(new):
                    return False
                if new.mode == CONTOURS:
                    detection = ("detector", "threshold", "blur", "length", "count", "depth", "depth_range", "cues")
                    if any(getattr(old.outline_art, key) != getattr(new.outline_art, key) for key in detection):
                        return False
                if new.mode == ETHEREAL and old.ethereal.spread != new.ethereal.spread:
                    return False
            auto = new.mode in SCENE_MODES
            dots = new.mode == DOTS
            if auto != self.auto or dots != (self.dots is not None) or (new.mode == CRT) != (self.crt is not None):
                return False
            if (previous.selection, previous.planar, previous.fast_tracking) != (
                    spec.selection, spec.planar, spec.fast_tracking):
                return False
            if tuple(layer.tracking_key() for layer in previous.subjects) != tuple(
                    layer.tracking_key() for layer in spec.subjects):
                return False
            if not spec.subjects and self.manual and old.subject_tracker != new.subject_tracker:
                return False
            if self.auto:
                if new.mode != COLLAGE:
                    self.media.limit(set())
                    self.media.anchors.clear()
                track = needs_scene_tracks(new)
                if track and (track != self.track
                              or old.graphics.detection_key() != new.graphics.detection_key()
                              or old.detail != new.detail or wants_body_matte(old) != wants_body_matte(new)):
                    if self.continuity is not None:
                        return False
                    self.tracker = None
                    self.raw = None
                elif track and self.tracker is not None:
                    self.tracker.configure(new.detail, new)
                    self.tracks = self.tracks[:new.max_boxes]
                self.track = track
            elif self.dots is not None and old.dots != new.dots:
                self.dots = DotsRenderer(new.dots)
            elif spec.subjects and (previous.subjects != spec.subjects or previous.edge != spec.edge):
                self.subject_effects = SubjectEffects(spec.subjects, self.subject_effects, previous.edge == spec.edge)
            elif self.manual and not spec.subjects and old != new:
                patch_size = self.effect.patch_size if self.effect is not None and previous.edge == spec.edge else None
                self.effect = Effect(new)
                self.effect.patch_size = patch_size
        self.spec = spec
        if self.original is not None and (not self.track or self.tracker is not None):
            if previous.edge != spec.edge:
                self.raw = preview_size(self.original, spec.edge)
                if self.effect is not None:
                    self.effect.patch_size = None
        self.last = None
        return True

    def paint(self):
        image = self.paint_look()
        look = self.spec.look
        if look is None:
            return image
        if look.global_dither.enabled and look.global_dither.opacity:
            sample = self.continuity.tone(image) if look.temporal.enabled else image
            image = apply_global_dither(image, look.global_dither, sample)
        if self.matte is not None:
            image = finish_isolation(self.raw, image, self.matte.mask(self.raw, look.isolation), look.isolation)
        return image

    def paint_look(self):
        frame = self.raw
        if self.auto:
            if self.spec.look.mode == SOFT_ASCII:
                if self.soft_ascii is None or self.soft_ascii.look != self.spec.look:
                    self.soft_ascii = SoftAsciiRenderer(self.spec.look)
            else:
                self.soft_ascii = None
            tracks = self.tracks if self.track else ()
            if tracks and self.track_size != (frame.shape[1], frame.shape[0]):
                w, h = self.track_size
                factor = np.float32((frame.shape[1]/w, frame.shape[0]/h))
                tracks = [transform_track(track, factor) for track in tracks]
            return paint_scene(frame, tracks, self.spec.look, self.index, self.fps,
                               self.tracker.crop_ids if self.track and self.tracker is not None else None,
                               self.media, self.soft_ascii, crt=self.crt,
                               mattes=self.tracker.mattes if self.track and self.tracker is not None else None,
                               continuity=self.continuity)
        if self.dots is not None:
            source = self.continuity.tone(frame) if self.continuity is not None else frame
            return finish_frame(self.dots.frame(source), frame, self.spec.look.finish)
        if self.subject_effects is not None:
            factors = np.float32((frame.shape[1]/self.original.shape[1], frame.shape[0]/self.original.shape[0]))
            return self.subject_effects.apply(frame.copy(), self.region, factors, self.continuity)
        if self.manual:
            quad = None
            if self.region is not None:
                region = self.region if self.spec.planar else box_corners(self.region)
                scale = np.float32((frame.shape[1] / self.original.shape[1],
                                    frame.shape[0] / self.original.shape[0]))
                quad = np.float32(region) * scale
            sample = self.continuity.tone(frame) if self.continuity is not None else None
            frame = frame.copy()
            self.effect.apply(frame, quad, self.spec.planar, sample)
        return frame

    def close(self):
        self.capture.release()
        self.media.close()

    def jump(self, index):
        self.capture.set(cv2.CAP_PROP_POS_FRAMES, index)
        position = self.capture.get(cv2.CAP_PROP_POS_FRAMES)
        if abs(position - index) > .5:
            raise ValueError("This video codec could not seek to the selected frame.")
        self.index = index - 1

    def frame_at(self, target, cancelled, progress, timing=None):
        timing = timing if timing is not None else FrameTiming()
        if target == self.index and self.raw is not None:
            if self.last is None:
                self.last = timing.run("effect", self.paint)
            return self.last
        seek = None
        history = PREROLL if self.continuity is not None else MATTING_PREROLL
        if self.track and (self.tracker is None or target < self.index or target > self.index + 15):
            seek = max(0, target-max(history, self.crt.frames.maxlen-1 if self.crt is not None else 0))
            if self.crt is not None:
                self.crt.clear()
            self.media.anchors.clear()
            self.tracker = SceneTracker(self.spec.look.detail, self.spec.look)
        elif self.manual and (self.iterator is None or target < self.index):
            seek = 0
            edge = 640 if self.spec.fast_tracking else 960
            if self.spec.subjects:
                factors = self.proxy_factors()
                layers = tuple(SubjectLayer(layer.look, scale_box(layer.box, factors)) for layer in self.spec.subjects)
                self.iterator = tracked_subjects(self.capture, layers, edge, self.spec.fast_tracking, self.guide)
            else:
                self.effect = Effect(self.spec.look)
                selection = self.mapped_selection()
                if self.spec.planar:
                    self.iterator = surface_frames(self.capture, selection, edge, self.spec.look.temporal, self.guide)
                else:
                    self.iterator = tracked_frames(self.capture, selection, edge,
                                                   engine=self.spec.look.subject_tracker, fast=self.spec.fast_tracking)
        elif self.crt is not None:
            if target < self.index or target > self.index+self.crt.frames.maxlen:
                seek = max(0, target-max(history, self.crt.frames.maxlen-1))
                self.crt.clear()
        elif not (self.track or self.manual) and (target < self.index or target > self.index+6):
            seek = max(0, target-history) if self.continuity is not None or self.matte is not None else target
        if seek is not None and self.continuity is not None:
            self.continuity = make_continuity(self.spec.look, self.spec.subjects, self.guide)
        if seek is not None and self.matte is not None:
            self.matte.reset()
        if seek is not None and not (seek == 0 and self.index == -1):
            timing.run("seek", self.jump, seek)
            timing.seeks += 1

        while self.index < target:
            if cancelled():
                raise Superseded
            timing.frames += 1
            if not (self.track or self.manual or self.crt is not None
                    or self.continuity is not None or self.matte is not None) and self.index+1 < target:
                if not timing.run("decode", self.capture.grab):
                    raise EOFError
                self.index += 1
                continue
            if self.manual:
                try:
                    original, self.region = timing.run("manual", next, self.iterator)
                except StopIteration as error:
                    raise EOFError from error
            else:
                ok, original = timing.run("decode", self.capture.read)
                if not ok:
                    raise EOFError
            self.original = original
            self.raw = self.last = None
            self.index += 1
            if self.matte is not None:
                timing.run("matting", self.matte.push, original)
            if self.continuity is not None:
                timing.run("tracking", self.continuity.push, original, self.index, self.spec.look)
            if self.track:
                work = timing.run("resize", preview_size, original, 640)
                self.track_size = work.shape[1], work.shape[0]
                self.tracks = timing.run("tracking", self.tracker.update, work, self.continuity)
                if self.continuity is not None:
                    timing.run("tracking", self.continuity.follow_mattes, work, self.tracks, self.tracker, self.spec.look)
                if self.index == target and self.spec.edge == 640:
                    self.raw = work
            if self.crt is not None:
                if self.continuity is not None and self.continuity.motion.cut:
                    self.crt.clear()
                timing.run("effect", self.crt.push, original, self.spec.look.crt,
                           self.tracks if self.track else (), self.track_size)
            if self.manual and self.index < target and self.index % 12 == 0:
                progress(self.index, target)
        if self.raw is None:
            self.raw = timing.run("resize", preview_size, self.original, self.spec.edge)
        self.last = timing.run("effect", self.paint)
        return self.last


class PreviewWorker:
    """Keep at most one pending request and one open video decoder."""

    def __init__(self, event=None):
        self.event = event
        self.phase = "idle"
        self.media_status = "Source video"
        self.proxy_progress = self.analysis_progress = None
        self.proxy_source = self.analysis_source = None
        self.condition = Condition()
        self.replies = Queue()
        self.pending = None
        self.serial = 0
        self.closed = False
        self.thread = Thread(target=self.run, daemon=True, name="Nexus preview")
        self.thread.start()

    def request(self, command, *args):
        with self.condition:
            self.serial += 1
            self.pending = (self.serial, command, args)
            if command in ("open", "reset"):
                self.proxy_source = self.analysis_source = None
            elif command == "frame":
                spec = args[0]
                self.proxy_source = spec.path if spec.use_proxy and spec.media and spec.media.heavy else None
                self.analysis_source = spec.path if wants_analysis(spec.look, spec.subjects) else None
            self.condition.notify()
            return self.serial

    def invalidate(self):
        with self.condition:
            self.serial += 1
            self.pending = None

    def stop(self):
        with self.condition:
            self.closed = True
            self.condition.notify()

    def set_phase(self, name):
        self.phase = name

    def report_proxy(self, done, total):
        self.proxy_progress = done, total

    def report_analysis(self, done, total):
        self.analysis_progress = done, total

    def notify(self, event, message, **details):
        if self.event is not None:
            self.event(event, message, **details)

    def run(self):
        stream = None
        resolved = None
        decode_path = None
        analysis_key, guide = None, None
        try:
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.pending is not None or self.closed)
                    if self.closed:
                        return
                    token, command, args = self.pending
                    self.pending = None

                def cancelled():
                    with self.condition:
                        return self.closed or self.serial != token

                def report(index, target):
                    self.replies.put((token, "progress", (index, target)))

                try:
                    if command == "reset":
                        if stream is not None:
                            stream.close()
                            stream = None
                        continue
                    if command == "open":
                        if stream is not None:
                            stream.close()
                            stream = None
                        resolved = analysis_key = guide = None
                        self.media_status = "Source video"
                        self.phase = "open"
                        result = inspect_clip(args[0])
                    else:
                        spec, frame = args
                        timing = FrameTiming(self.set_phase)
                        started = perf_counter()
                        proxy = spec.use_proxy and spec.media is not None and spec.media.heavy
                        key = spec.path, spec.media if proxy else None
                        if key != resolved:
                            if stream is not None:
                                stream.close()
                                stream = None
                            decode_path = spec.path
                            self.media_status = "Source video"
                            if proxy:
                                self.proxy_progress = (0, spec.media.frames)
                                self.media_status = "Preparing preview copy"
                                try:
                                    decode_path, cached = timing.run("proxy", ensure_proxy, spec.path, spec.media,
                                        lambda: self.closed or self.proxy_source != spec.path, self.report_proxy)
                                except ProxyCancelled:
                                    self.media_status = "Source video"
                                    raise
                                except (ValueError, OSError) as error:
                                    self.media_status = "Source video · preview copy unavailable"
                                    self.notify("Proxy fallback", str(error), severity="warning", file=spec.path.name)
                                else:
                                    w, h = spec.media.proxy_size
                                    self.media_status = f"Preview copy · {w} × {h}"
                                    self.notify("Preview copy", "Reused cached copy." if cached else "Built local copy.",
                                                file=spec.path.name, dimensions=f"{w} × {h}",
                                                milliseconds=round(timing.stages["proxy"]))
                            resolved = key
                        if cancelled():
                            raise Superseded
                        if stream is not None and stream.spec != spec and not stream.retune(spec):
                            stream.close()
                            stream = None
                        if stream is None:
                            active = wants_analysis(spec.look, spec.subjects)
                            if active and analysis_key != spec.path:
                                self.analysis_progress = (0, spec.media.frames if spec.media else 0)
                                guide, cached = timing.run("analysis", ensure_analysis, spec.path,
                                    lambda: self.closed or self.analysis_source != spec.path, self.report_analysis)
                                self.notify("Footage analysis", "Reused cached motion." if cached else "Analyzed motion.",
                                            file=spec.path.name, frames=len(guide.steps))
                                analysis_key = spec.path
                            if cancelled():
                                raise Superseded
                            stream = timing.run("setup", Stream, spec, decode_path, guide if active else None)
                        image = stream.frame_at(frame, cancelled, report, timing)
                        result = frame, image, {"stages": timing.stages, "frames_read": timing.frames,
                                                "seeks": timing.seeks, "worker_ms": (perf_counter()-started)*1000,
                                                "media": self.media_status}
                except (Superseded, ProxyCancelled, AnalysisCancelled):
                    continue
                except EOFError:
                    expected = spec.media.frames if command == "frame" and spec.media is not None else 0
                    if expected and frame < expected:
                        message = f"The decoder stopped before frame {frame+1:,} of {expected:,}."
                        self.notify("Unexpected end", message, severity="error", file=spec.path.name,
                                    frame=frame+1, stage=self.phase)
                        if stream is not None:
                            stream.close()
                            stream = None
                        self.replies.put((token, "error", message))
                    else:
                        self.replies.put((token, "end", None))
                except Exception as error:
                    self.notify("Preview error", str(error) or type(error).__name__, severity="error",
                                stage=self.phase, file=(args[0].name if command == "open" else
                                                       args[0].path.name if command == "frame" else None),
                                frame=(args[1]+1 if command == "frame" else 1),
                                trace=traceback.format_exc(limit=8))
                    if stream is not None:
                        stream.close()
                        stream = None
                    self.replies.put((token, "error", str(error) or "Unknown video error."))
                else:
                    if not cancelled():
                        self.replies.put((token, command, result))
                finally:
                    self.phase = "idle"
        finally:
            if stream is not None:
                stream.close()
