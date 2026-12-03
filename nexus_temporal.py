"""Short-history, motion-compensated tracking and tone stabilization."""

from dataclasses import dataclass

import cv2
import numpy as np

from creative_settings import CONTOURS, ETHEREAL
from ethereal_art import body_mask
from nexus_paths import sample_path


PREROLL = 24
CURVE_POINTS = 64
CURVE_ORDER = (np.arange(CURVE_POINTS)[:, None] + np.arange(CURVE_POINTS)) % CURVE_POINTS


def adaptive_weight(options, distance, scale):
    """Trust slow observations less, while keeping fast movement responsive."""
    base = max(.07, 1-options.strength/100)
    speed = np.minimum(1., np.asarray(distance)/max(.001, scale))
    return base + (1-base)*speed*(.25+.75*options.response/100)


class FrameMotion:
    def __init__(self):
        self.frame = None
        self.gray = None
        self.flow = None
        self.cut = False
        self.size = None
        self.grid = self.maps = None

    def push(self, frame, guide=None, index=0):
        h,w = frame.shape[:2]
        scale = min(1., 224/max(w,h))
        size = max(1,round(w*scale)), max(1,round(h*scale))
        reduced = cv2.resize(frame, size, interpolation=cv2.INTER_AREA) if size != (w,h) else frame
        gray = cv2.cvtColor(reduced, cv2.COLOR_BGR2GRAY)
        self.flow = self.maps = None
        self.cut = False
        if self.size != size:
            self.cut = self.size is not None
            y,x = np.indices((size[1],size[0]), dtype=np.float32)
            self.grid = x,y
        elif self.frame is not None:
            distance = cv2.absdiff(reduced, self.frame).max(axis=2)
            self.cut = ((guide is not None and guide.cut_at(index)) or
                        (distance.mean() > 48 and np.count_nonzero(distance>37) > distance.size*.57))
            if not self.cut and min(size) >= 8 and np.any(distance):
                self.flow = cv2.calcOpticalFlowFarneback(gray, self.gray, None, .5, 3, 17, 3, 5, 1.15, 0)
                prior = guide.prior(index, size) if guide is not None else None
                if prior is not None:
                    motion, confidence = prior
                    self.flow += (motion-self.flow)*confidence[:, :, None]*.56
                x,y = self.grid
                self.maps = x+self.flow[:,:,0], y+self.flow[:,:,1]
        self.frame, self.gray, self.size = reduced, gray, size

    def warp(self, previous):
        if self.maps is None:
            return previous
        return cv2.remap(previous, *self.maps, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)

    def move(self, points):
        if self.flow is None:
            return points
        # Solve p(previous) = q(current) + backward_flow(q).
        size = np.float32(self.size)
        start = np.asarray(points, dtype=np.float32)*size
        estimate = start.copy()
        for _ in range(2):
            x,y = np.clip(np.rint(estimate), (0,0), size-1).astype(int).T
            estimate = start - self.flow[y,x]
        return estimate / size

    def region_shift(self, center, extent, source_size):
        source_size = np.float32(source_size)
        offsets = np.float32(((-.25,-.25),(0,-.25),(.25,-.25),(-.25,0),(0,0),(.25,0),
                              (-.25,.25),(0,.25),(.25,.25)))
        sites = (center + offsets*extent) / source_size
        movement = np.median(self.move(sites)-sites, axis=0)*source_size
        cap = np.maximum(2,extent*.32)
        return np.clip(movement,-cap,cap)


@dataclass
class Contour:
    identity: int
    points: np.ndarray
    seen: int
    hits: int
    visibility: float


def aligned_curve(reference, candidate):
    # The contour detector can choose a different start vertex or winding each scan.
    forward = candidate[CURVE_ORDER]
    backward = candidate[::-1][CURVE_ORDER]
    a = np.square(forward-reference).sum(axis=(1,2))
    b = np.square(backward-reference).sum(axis=(1,2))
    return forward[np.argmin(a)] if a.min() <= b.min() else backward[np.argmin(b)]


class OutlineContinuity:
    def __init__(self):
        self.curves = []
        self.last_scan = -10000
        self.next_id = 0

    def update(self, frame, index, style, settings, motion):
        from outline_art import detect_contours

        if motion.cut:
            self.curves.clear()
            self.last_scan = -10000
        if self.curves and motion.flow is not None:
            points = np.concatenate([curve.points for curve in self.curves])
            moved = motion.move(points).reshape(-1, CURVE_POINTS, 2)
            for curve, points in zip(self.curves, moved):
                curve.points = points
        if index-self.last_scan >= settings.outline_interval:
            initial = self.last_scan == -10000
            self.last_scan = index
            size = np.float32(frame.shape[1::-1])
            candidates = [sample_path(path/size, CURVE_POINTS+1, closed=True)[0][:-1].astype(np.float32)
                          for path in detect_contours(frame, style) if len(path)>2]
            matches = []
            if self.curves and candidates:
                paths = np.asarray(candidates)
                centers = paths.mean(axis=1)
                extents = np.linalg.norm(np.ptp(paths, axis=1), axis=1)
                for i, old in enumerate(self.curves):
                    center = old.points.mean(axis=0)
                    extent = np.linalg.norm(np.ptp(old.points, axis=0))
                    gap = np.linalg.norm(centers-center, axis=1)
                    ratios = extents/max(.001, extent)
                    for j in np.flatnonzero((ratios > .51) & (ratios < 1.95) & (gap < .015+extent*.25)):
                        matches.append((gap[j] + abs(np.log(ratios[j]))*.05, i, j))
            linked, claimed = set(), set()
            for _,i,j in sorted(matches):
                if i in linked or j in claimed:
                    continue
                linked.add(i)
                claimed.add(j)
                old, observed = self.curves[i], candidates[j]
                observed = aligned_curve(old.points, observed)
                error = np.linalg.norm(observed-old.points,axis=1).mean()
                weight = adaptive_weight(settings,error,.032)
                old.points += (observed-old.points)*weight
                old.seen = index
                old.hits += 1
            self.curves = [curve for curve in self.curves if index-curve.seen <=
                           settings.outline_interval + (settings.hold if curve.hits>=settings.confirm else 0)]
            for j,path in enumerate(candidates):
                if j in claimed or len(self.curves) >= style.count:
                    continue
                self.curves.append(Contour(self.next_id,path,index,settings.confirm if initial else 1,
                                           1. if initial else 0.))
                self.next_id += 1
        age = settings.outline_interval+settings.hold
        self.curves = [curve for curve in self.curves if index-curve.seen <= age]
        for curve in self.curves:
            if curve.hits >= settings.confirm:
                stale = max(0,index-curve.seen-settings.outline_interval)
                if stale:
                    remaining = max(0., 1-stale/max(1,settings.hold))
                    fade = remaining*remaining*(3-2*remaining)
                    curve.visibility = min(curve.visibility, fade)
                else:
                    curve.visibility += (1-curve.visibility)*.46

    def paths(self, frame, confirm):
        size = np.float32(frame.shape[1::-1])
        return [(curve.identity, curve.points*size, curve.visibility) for curve in self.curves
                if curve.hits>=confirm and curve.visibility>.03]


class Continuity:
    def __init__(self, options, layer_strengths=(), guide=None):
        self.options = options
        self.guide = guide
        self.motion = FrameMotion()
        self.outline = OutlineContinuity()
        self.lumas = dict.fromkeys({options.strength, *layer_strengths} - {0})
        self.masks = {}
        self.last_scan = None
        self.mask_age = {}

    def push(self, frame, index, look):
        self.motion.push(frame, self.guide, index)
        current = self.motion.gray
        if self.motion.cut:
            self.masks.clear()
            self.mask_age.clear()
            self.last_scan = None
        for strength, previous in self.lumas.items():
            if previous is None or self.motion.cut or previous.shape != current.shape:
                self.lumas[strength] = current
            else:
                prior = self.motion.warp(previous)
                difference = cv2.absdiff(current, prior).astype(np.float32)
                weight = strength/100 * np.maximum(0,1-difference/31)
                self.lumas[strength] = np.uint8(np.rint(current + (prior.astype(np.float32)-current)*weight))
        if look.mode == CONTOURS:
            self.outline.update(frame,index,look.outline_art,self.options,self.motion)

    def tone(self, frame, strength=None):
        luma = self.lumas.get(self.options.strength if strength is None else strength)
        if luma is None:
            return frame
        delta = cv2.subtract(luma,self.motion.gray,dtype=cv2.CV_16S)
        delta = cv2.resize(delta, frame.shape[1::-1], interpolation=cv2.INTER_LINEAR)
        return cv2.add(frame, cv2.merge((delta,delta,delta)), dtype=cv2.CV_8U)

    def follow_mattes(self, frame, tracks, tracker, look):
        if look.mode != ETHEREAL or tracker.mattes is None:
            return
        blobs = tracker.blobs
        scan = (id(blobs), blobs.scan_count)
        observed = {blob.id: tracker.mattes[blob.id] for blob in blobs.blobs
                    if not blob.missed and blob.id in tracker.mattes
                    and tuple(blob.position) in blobs.semantic.mattes} if scan != self.last_scan else {}
        self.last_scan = scan
        size = self.motion.size
        scale = np.float32(size) / frame.shape[1::-1]
        active = {}
        age = {}
        for identity,center,_,_,extent in tracks:
            old = self.masks.get(identity)
            current = observed.get(identity)
            if old is not None:
                old = self.motion.warp(old)
            if current is not None:
                measurement = np.zeros((size[1],size[0]),np.uint8)
                body_mask(measurement,center*scale,extent*scale*look.ethereal.spread/100,current)
                weight = max(.24,1-self.options.strength/100)
                active[identity] = measurement if old is None else cv2.addWeighted(measurement,weight,old,1-weight,0)
                age[identity] = 0
            elif old is not None:
                missed = self.mask_age[identity]+1
                if missed < tracker.config.interval + self.options.hold:
                    active[identity] = old if missed < tracker.config.interval else cv2.convertScaleAbs(
                        old, alpha=.5 ** (2/max(1, self.options.hold)))
                    age[identity] = missed
        self.masks,self.mask_age = active,age

    def matte(self):
        return self.masks


def make_continuity(look, subjects=(), guide=None):
    if look is None:
        return None
    enabled = [layer.look.temporal for layer in subjects if layer.look.temporal.enabled]
    if not look.temporal.enabled and not enabled and guide is None:
        return None
    tuning = look.temporal if look.temporal.enabled or not enabled else enabled[0]
    return Continuity(tuning, (options.strength for options in enabled), guide)
