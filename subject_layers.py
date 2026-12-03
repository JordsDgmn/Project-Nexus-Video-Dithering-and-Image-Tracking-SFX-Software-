"""Independent subject tracks that decode and resize each frame only once."""

from dataclasses import dataclass

import cv2
import numpy as np

from nexus_temporal import adaptive_weight
from studio_effects import DITHER, FULL_FRAME_MODES, MOSAIC, SIGNAL, Effect, Look, box_corners

MAX_SUBJECTS = 5


@dataclass(frozen=True)
class SubjectLayer:
    look: Look
    box: tuple[int, int, int, int] | None = None
    slot: int = 0

    def tracking_key(self):
        return self.box, self.look.subject_tracker, self.look.subject_motion, self.look.temporal


def scale_box(box, factors):
    x, y, w, h = box
    fx, fy = factors
    left, top = round(x*fx), round(y*fy)
    return left, top, max(1, round((x+w)*fx)-left), max(1, round((y+h)*fy)-top)


class SubjectTrack:
    def __init__(self, frame, box, look, fast):
        self.look, self.options, self.fast = look, look.subject_motion, fast
        self.template = cv2.cvtColor(self.crop(frame, box), cv2.COLOR_BGR2GRAY)
        self.template_has_detail = cv2.meanStdDev(self.template)[1].item() >= 3
        self.last = np.float32(box)
        self.filtered = self.last.copy()
        self.gap = 0
        self.start(frame, box)

    @staticmethod
    def crop(frame, box):
        x, y, w, h = box
        return frame[y:y+h, x:x+w]

    def start(self, frame, box):
        if self.look.subject_tracker == "KCF":
            self.tracker = cv2.TrackerKCF_create()
        else:
            params = cv2.TrackerCSRT_Params()
            params.padding = max(1., min(5., 3*self.options.search / 100))
            if self.fast:
                params.template_size = 110.
                params.number_of_scales = 13
                params.admm_iterations = 2
                params.use_segmentation = False
            self.tracker = cv2.TrackerCSRT_create(params)
        if self.tracker.init(frame, tuple(map(int, box))) is False:
            raise ValueError("Could not initialize a subject layer. Try a larger textured region.")

    def recover(self, frame):
        x, y, w, h = map(int, self.last)
        reach = self.options.search/100
        if self.options.max_step:
            reach = min(reach, (self.gap+1)*self.options.max_step/100)
        dx, dy = max(5, round(w*reach)), max(5, round(h*reach))
        height, width = frame.shape[:2]
        left, top = max(0, x-dx), max(0, y-dy)
        right, bottom = min(width, x+w+dx), min(height, y+h+dy)
        sw, sh = self.template.shape[::-1]
        if right-left < sw or bottom-top < sh or not self.template_has_detail:
            return None
        gray = cv2.cvtColor(frame[top:bottom, left:right], cv2.COLOR_BGR2GRAY)
        heat = cv2.matchTemplate(gray, self.template, cv2.TM_CCOEFF_NORMED)
        _, score, _, (ax, ay) = cv2.minMaxLoc(heat)
        return (ax+left, ay+top, sw, sh) if score >= self.options.similarity/100 else None

    def update(self, frame, guide=None, index=0):
        if guide is not None and guide.cut_at(index):
            self.tracker = None
            self.gap = max(self.options.hold, self.look.temporal.hold)
            return None
        if guide is not None:
            center = self.last[:2] + self.last[2:]/2
            predicted = guide.predict(index, center[None], frame.shape[1::-1])[0]
            shift = np.clip(predicted-center, -self.last[2:]*.4, self.last[2:]*.4)
            self.last[:2] += shift
            self.filtered[:2] += shift
        found, candidate = self.tracker.update(frame) if self.tracker is not None else (False, None)
        if found:
            rect = np.float32(candidate)
            delta = np.abs(rect[:2]+rect[2:]/2-self.last[:2]-self.last[2:]/2)
            reach = self.options.max_step/100
            found = (min(rect[2:]) > 2
                     and (not reach or np.all(delta <= np.maximum(2, self.last[2:]*reach))))
            if found and self.template_has_detail:
                x, y, w, h = map(int, rect)
                crop = frame[max(0, y):max(0, y+h), max(0, x):max(0, x+w)]
                found = bool(crop.size) and cv2.meanStdDev(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY))[1].item() >= 2.5
        if not found:
            self.tracker = None
            recovering = self.recover(frame) if self.options.recover else None
            if recovering is not None:
                self.start(frame, recovering)
                candidate = recovering
                found = True
        if found:
            box = np.float32(candidate)
            if self.look.temporal.enabled:
                delta = np.linalg.norm(box-self.filtered)
                gain = adaptive_weight(self.look.temporal,delta,max(3.,np.mean(box[2:])*.18))
                self.filtered += (box-self.filtered)*gain
            elif self.gap:
                self.filtered = box
            else:
                self.filtered = self.filtered + (box-self.filtered)*(1-self.options.smoothing/100)
            self.last = box
            self.gap = 0
        else:
            self.gap += 1
        hold = max(self.options.hold,self.look.temporal.hold) if self.look.temporal.enabled else self.options.hold
        if not found and self.gap > hold:
            return None
        return tuple(map(int, np.rint(self.filtered)))


def tracked_subjects(capture, layers, edge, fast=False, guide=None):
    ok, frame = capture.read()
    if not ok:
        raise ValueError("Could not decode the first video frame.")
    height, width = frame.shape[:2]
    boxes = tuple(layer.box for layer in layers)
    if (not 1 <= len(layers) <= MAX_SUBJECTS
            or any(layer.look.mode in FULL_FRAME_MODES for layer in layers)):
        raise ValueError("Choose up to five subject boxes with region looks.")
    if any(not box or len(box) != 4 or box[0] < 0 or box[1] < 0 or min(box[2:]) < 4
           or box[0]+box[2] > width or box[1]+box[3] > height for box in boxes):
        raise ValueError("Each subject box must fit inside the first video frame.")

    smallest = min(min(box[2:]) for box in boxes)
    factor = min(1., max(edge/max(width, height), 32/smallest))
    size = round(width*factor), round(height*factor)
    factors = size[0]/width, size[1]/height
    inverse = 1/factors[0], 1/factors[1]

    def working(image):
        return cv2.resize(image, size, interpolation=cv2.INTER_AREA) if size != (width, height) else image

    scaled = working(frame)
    trackers = tuple(SubjectTrack(scaled, scale_box(box, factors), layer.look, fast)
                     for layer, box in zip(layers, boxes))
    yield frame, boxes
    index = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        scaled = working(frame)
        index += 1
        regions = [tracker.update(scaled, guide, index) for tracker in trackers]
        yield frame, tuple(scale_box(box, inverse) if box else None for box in regions)


class SubjectEffects:
    def __init__(self, layers, previous=None, same_edge=True):
        old = previous.effects if previous is not None else ()
        self.effects = []
        for index, layer in enumerate(layers):
            existing = old[index] if index < len(old) else None
            if existing is not None and layer.look == existing.look:
                self.effects.append(existing)
                if not same_edge:
                    existing.patch_size = None
            else:
                self.effects.append(Effect(layer.look))

    def apply(self, frame, regions, factors, continuity=None):
        # Sample the original clip before compositing any layers.
        samples = {}
        if continuity is not None:
            strengths = {effect.look.temporal.strength for effect in self.effects
                         if effect.look.temporal.enabled and effect.look.mode in (DITHER, MOSAIC, SIGNAL)}
            samples = {strength: continuity.tone(frame, strength) for strength in strengths if strength}
        for effect, box in zip(self.effects, regions):
            if box is not None:
                options = effect.look.temporal
                sample = samples.get(options.strength) if options.enabled else None
                effect.apply(frame, box_corners(box)*factors, False, sample)
            elif len(self.effects) == 1:
                effect.apply(frame, None, False)
        return frame
