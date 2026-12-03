"""Render a subject or surface track and its per-frame positions."""

from contextlib import nullcontext
import csv
import math
from pathlib import Path
import tempfile

import cv2
import numpy as np

from collage_art import CollageMedia
from creative_settings import CRT, SOFT_ASCII
from crt_art import CRTFrames, history_frames
from soft_ascii import SoftAsciiRenderer
from dots_effect import DOTS, DotsRenderer
from graphics_settings import needs_scene_tracks
from nexus_video import H264Writer, verify_h264
from scene_effects import SCENE_MODES, SceneTracker, paint_scene, transform_track
from nexus_finish import finish_frame
from nexus_analysis import AnalysisCancelled, ensure_analysis, requested as wants_analysis
from nexus_isolation import PersonMatte, finish_isolation
from nexus_temporal import make_continuity
from tracked_dither import apply_global_dither
from studio_effects import Effect, QUALITY, box_corners, surface_frames
from track import tracked_frames
from subject_layers import SubjectEffects, tracked_subjects


class Cancelled(Exception):
    pass


def decoded_frames(capture):
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        yield frame, None


def writes_tracking_data(look):
    return look.mode != DOTS and needs_scene_tracks(look)


def export_track(source, selection, destination, look, planar, cancel, progress, finalizing=None, *, subjects=(), analysis_progress=None):
    positions = destination.with_suffix(".csv")
    if destination.suffix.lower() != ".mp4":
        raise ValueError("Save the output as an MP4 file.")
    is_dots = look.mode == DOTS
    has_data = writes_tracking_data(look)
    targets = (destination, positions) if has_data else (destination,)
    if any(path.exists() or path.is_symlink() for path in targets):
        raise ValueError("An output already exists. Choose another filename.")
    look.validate()
    automatic = look.mode in SCENE_MODES
    effect = None if automatic or is_dots or subjects else Effect(look)
    layers = SubjectEffects(subjects) if subjects else None
    dots = DotsRenderer(look.dots) if is_dots else None
    soft = SoftAsciiRenderer(look) if look.mode == SOFT_ASCII else None
    scene = SceneTracker(look.detail, look) if automatic and has_data else None
    guide = None
    if wants_analysis(look, subjects):
        try:
            guide, _ = ensure_analysis(source, cancel.is_set, analysis_progress or (lambda *_: None))
        except AnalysisCancelled as error:
            raise Cancelled from error
    continuity = make_continuity(look, subjects, guide)
    matte = PersonMatte(640) if look.isolation.active else None

    media = CollageMedia()
    capture = cv2.VideoCapture(str(source))
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            raise ValueError("Could not read the video's frame rate.")
        crt = CRTFrames(history_frames(look.crt, fps)) if look.mode == CRT else None
        total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if width <= 0 or height <= 0:
            raise ValueError("Could not read the video's size.")
        scale = QUALITY[look.quality]
        render_size = (max(2, round(width * scale)), max(2, round(height * scale)))
        render_w, render_h = render_size
        padded_size = (render_w + render_w % 2, render_h + render_h % 2)
        factors = np.float32((render_w / width, render_h / height))
        resize = render_size != (width, height)
        pad = padded_size != render_size
        lost = set()
        count = 0
        if subjects:
            tracks = tracked_subjects(capture, subjects, 960, guide=guide)
        elif automatic or is_dots:
            tracks = decoded_frames(capture)
        else:
            tracks = surface_frames(capture, selection, temporal=look.temporal, guide=guide) if planar else tracked_frames(
                capture, selection, max_tracking_edge=960, engine=look.subject_tracker
            )

        with tempfile.TemporaryDirectory(prefix=".nexus-", dir=destination.parent) as stage:
            preview = Path(stage) / "preview.mp4"
            data = Path(stage) / "positions.csv"
            with H264Writer(preview, fps, padded_size) as writer:
                csv_file = data.open("w", encoding="utf-8", newline="") if has_data else nullcontext()
                with csv_file as stream:
                    rows = csv.writer(stream) if stream is not None else None
                    header = ("frame", "status", "x", "y", "width", "height")
                    corners = ("tl_x", "tl_y", "tr_x", "tr_y", "br_x", "br_y", "bl_x", "bl_y")
                    if automatic and rows is not None:
                        rows.writerow(("frame", "status", "id", "center_x", "center_y", "radius"))
                    elif rows is not None:
                        rows.writerow((header + ("layer",)) if len(subjects) > 1 else header + corners if planar else header)
                    for index, (frame, region) in enumerate(tracks):
                        if cancel.is_set():
                            raise Cancelled
                        if frame.shape[:2] != (height, width):
                            raise ValueError("The video size changed during tracking.")
                        if continuity is not None:
                            continuity.push(frame, index, look)
                        if scene is not None:
                            region = scene.update(frame, continuity)
                            if continuity is not None:
                                continuity.follow_mattes(frame, region, scene, look)
                        quad = None
                        if subjects:
                            for layer_id, box in enumerate(region, 1):
                                fields = box if box is not None else ("",)*4
                                status = "tracked" if box is not None else "lost"
                                rows.writerow((index, status, *fields, *((subjects[layer_id-1].slot or layer_id,) if len(subjects)>1 else ())))
                            if any(box is None for box in region):
                                lost.add(index)
                        elif automatic and rows is not None:
                            if region:
                                for identity, center, radius, _, _ in region:
                                    rows.writerow((index, "tracked", identity,
                                                   round(float(center[0]), 2), round(float(center[1]), 2),
                                                   round(radius, 2)))
                            else:
                                lost.add(index)
                                rows.writerow((index, "lost", "", "", "", ""))
                        elif rows is None:
                            pass
                        elif region is None:
                            lost.add(index)
                            rows.writerow((index, "lost", *([""] * (12 if planar else 4))))
                        elif planar:
                            quad = region
                            rows.writerow((index, "tracked", *cv2.boundingRect(quad),
                                           *[round(float(v), 2) for v in quad.flat]))
                        else:
                            quad = box_corners(region)
                            rows.writerow((index, "tracked", *region))
                        if crt is not None:
                            if continuity is not None and continuity.motion.cut:
                                crt.clear()
                            crt.push(frame, look.crt, region or ())
                        if resize:
                            frame = cv2.resize(frame, render_size, interpolation=cv2.INTER_AREA)
                            if quad is not None:
                                quad = quad * factors
                        clean = frame
                        alpha = None
                        if matte is not None:
                            matte.push(frame)
                            alpha = matte.mask(frame, look.isolation)
                            if look.isolation.scoped and not (automatic or is_dots):
                                frame = frame.copy()
                        if subjects:
                            frame = layers.apply(frame, region, factors, continuity)
                        elif automatic:
                            region = region or ()
                            if resize:
                                region = [transform_track(track, factors) for track in region]
                            frame = paint_scene(frame, region, look, index, fps,
                                                scene.crop_ids if scene is not None else None, media, soft, crt=crt,
                                                mattes=scene.mattes if scene is not None else None,
                                                continuity=continuity)
                        elif is_dots:
                            sample = continuity.tone(frame) if continuity is not None else frame
                            frame = finish_frame(dots.frame(sample), frame, look.finish)
                        else:
                            sample = continuity.tone(frame) if continuity is not None else None
                            effect.apply(frame, quad, planar, sample)
                        if look.global_dither.enabled and look.global_dither.opacity:
                            sample = continuity.tone(frame) if look.temporal.enabled else frame
                            frame = apply_global_dither(frame, look.global_dither, sample)
                        if matte is not None:
                            frame = finish_isolation(clean, frame, alpha, look.isolation)
                        if pad:
                            frame = cv2.copyMakeBorder(frame, 0, padded_size[1] - render_h, 0,
                                                       padded_size[0] - render_w, cv2.BORDER_REPLICATE)
                        writer.write(frame)
                        count = index + 1
                        if count == 1 or count % 5 == 0:
                            progress(count, total)
                progress(count, total)
                if finalizing is not None:
                    finalizing()
                if not writer.finish(cancel):
                    raise Cancelled

            verify_h264(preview, count, padded_size, fps)
            if cancel.is_set():
                raise Cancelled
            if not has_data:
                preview.rename(destination)
                return count, lost
            positions = data.rename(positions)
            try:
                preview.rename(destination)
            except OSError:
                positions.unlink()
                raise
        return count, lost
    finally:
        capture.release()
        media.close()
