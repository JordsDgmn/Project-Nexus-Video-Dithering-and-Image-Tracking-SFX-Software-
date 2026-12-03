"""Connected-component detection and persistent blob IDs."""

from collections import deque
from dataclasses import dataclass
from typing import NamedTuple

import cv2
import numpy as np

from nexus_temporal import adaptive_weight
from nexus_detection import COLOR_DETECTORS, SEMANTIC_DETECTORS, SemanticDetector, color_mask


class Region(NamedTuple):
    id: int
    position: np.ndarray
    size: float
    trail: np.ndarray
    extent: np.ndarray


@dataclass
class Blob:
    id: int
    position: np.ndarray
    extent: np.ndarray
    velocity: np.ndarray
    smooth: np.ndarray
    trail: deque
    missed: int = 0
    hits: int = 1


KERNEL = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))


class BlobTracker:
    def __init__(self):
        self.previous = None
        self.blobs = []
        self.next_id = 1
        self.count = 0
        self.last_detection = -1000
        self.scan_count = 0
        self.semantic = SemanticDetector()
        self.mattes = {}

    def update(self, gray, settings, limit, response, image=None, silhouette=False, continuity=None):
        height, width = gray.shape
        motion = settings.detector == "Motion blobs"
        self.blobs = self.blobs[:limit]
        steady = continuity.options if continuity is not None else None
        if steady is not None:
            for blob in self.blobs:
                shift = continuity.motion.region_shift(blob.position,blob.extent,(width,height))
                blob.position += shift
                blob.smooth += shift
        elapsed = self.count - self.last_detection
        if elapsed >= settings.interval:
            boxes = self.detect(gray, settings, limit, image, silhouette, steady is not None)
            self.match(boxes, limit, max(1, min(settings.interval, elapsed)), min(height, width), steady)
            if silhouette:
                observed = self.semantic.mattes
                self.mattes = {blob.id: mask for blob in self.blobs
                               if (mask := (self.mattes.get(blob.id) if blob.missed else
                                            observed.get(tuple(blob.position)))) is not None}
            else:
                self.mattes.clear()
            self.last_detection = self.count
            self.scan_count += 1
        elif steady is None:
            for blob in self.blobs:
                blob.position = blob.position + blob.velocity
        if motion:
            self.previous = cv2.GaussianBlur(gray, (5, 5), 0)
        self.count += 1

        alpha = .18 + .82 * response / 100
        for blob in self.blobs:
            blob.position = np.clip(blob.position, (0, 0), (width - 1, height - 1)).astype(np.float32)
            follow = alpha if steady is None else adaptive_weight(steady,np.linalg.norm(blob.position-blob.smooth),
                                                                   max(2.,float(np.mean(blob.extent))*.21))
            blob.smooth = follow * blob.position + (1 - follow) * blob.smooth
            blob.trail.append(blob.smooth.copy())
        return [Region(blob.id, blob.smooth, float(np.mean(blob.extent)) / 2,
                       np.array(blob.trail), blob.extent) for blob in self.blobs
                if steady is None or blob.hits >= steady.confirm]

    def detect(self, gray, settings, limit, image=None, silhouette=False, stable=False):
        name = settings.detector
        if name in SEMANTIC_DETECTORS:
            raw = self.semantic.boxes(image, gray, settings, limit, silhouette, stable)
            candidates = [(float(w*h), x, y, w, h) for x, y, w, h in raw]
        else:
            if name in COLOR_DETECTORS:
                mask = color_mask(image, settings)
            else:
                smoothed = cv2.GaussianBlur(gray, (5, 5), 0)
                if name == "Motion blobs":
                    if self.previous is None:
                        return []
                    change = cv2.absdiff(smoothed, self.previous)
                    mask = cv2.compare(change, settings.threshold, cv2.CMP_GE)
                    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, KERNEL)
                else:
                    mask = cv2.compare(smoothed, settings.threshold,
                                       cv2.CMP_GE if name == "Bright blobs" else cv2.CMP_LE)
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, KERNEL)
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            candidates = [(cv2.contourArea(contour), *cv2.boundingRect(contour)) for contour in contours]
        height, width = gray.shape
        area = height*width
        lo, hi = max(7, area*settings.min_size/10000), area*settings.max_size/10000
        spacing = min(height, width)*settings.spacing/100
        selected = []
        for area, x, y, w, h in sorted(candidates, key=lambda item: -item[0]):
            left, top = max(0, x), max(0, y)
            right, bottom = min(width, x+w), min(height, y+h)
            if not lo <= area <= hi or right <= left or bottom <= top:
                continue
            center = np.float32(((left+right)/2, (top+bottom)/2))
            extent = np.float32((right-left, bottom-top))
            if all(np.linalg.norm(center - pos) >= spacing for pos, _ in selected):
                selected.append((center, extent))
            if len(selected) >= limit:
                break
        return selected

    def match(self, candidates, limit, elapsed, frame_edge, steady=None):
        pairs = []
        for i, blob in enumerate(self.blobs):
            estimate = blob.position if steady is not None else blob.position + blob.velocity
            for j, (center, extent) in enumerate(candidates):
                dist = float(np.linalg.norm(estimate - center))
                distance_limit = max(frame_edge*.045,np.mean(blob.extent)*.52) if steady else max(frame_edge*.09,np.mean(blob.extent)*.78)
                if dist < distance_limit:
                    area_scale = (float(np.prod(extent)) + 1) / (float(np.prod(blob.extent)) + 1)
                    if .20 < area_scale < 5:
                        pairs.append((dist + abs(np.log(area_scale)) * 7, i, j))
        used_blobs, used_candidates = set(), set()
        for _, i, j in sorted(pairs):
            if i in used_blobs or j in used_candidates:
                continue
            blob = self.blobs[i]
            center, extent = candidates[j]
            previous_observation = blob.position - blob.velocity * max(0, elapsed - 1)
            motion = (center - previous_observation) / elapsed
            blob.velocity = motion * .70 + blob.velocity * .30
            blob.position = center.copy()
            blend = .55 if steady is None else adaptive_weight(steady,np.linalg.norm(extent-blob.extent),
                                                                  max(3.,float(np.mean(blob.extent))*.38))
            blob.extent = blend*extent + (1-blend)*blob.extent
            blob.missed = 0
            blob.hits += 1
            used_blobs.add(i)
            used_candidates.add(j)
        kept = []
        for i, blob in enumerate(self.blobs):
            if i not in used_blobs:
                blob.missed += 1
                blob.velocity *= .7
            maximum = 2 if steady is None else 1+(steady.hold+elapsed-1)//elapsed
            if blob.missed < maximum:
                kept.append(blob)
        self.blobs = kept
        for j, (position, extent) in enumerate(candidates):
            if j in used_candidates:
                continue
            if len(self.blobs) == limit:
                break
            self.blobs.append(Blob(self.next_id, position.copy(), extent.copy(), np.zeros(2, np.float32),
                                   position.copy(), deque(maxlen=16),
                                   hits=steady.confirm if steady and self.scan_count == 0 else 1))
            self.next_id += 1
