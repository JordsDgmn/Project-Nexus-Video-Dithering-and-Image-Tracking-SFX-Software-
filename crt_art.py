"""CPU CRT emulation with a bounded, causal frame history."""

from collections import deque
from functools import lru_cache

import cv2
import numpy as np

from nexus_isolation import blend_region
from nexus_paths import trail_ages


CRT_TAPS = 12
PALETTES = {
    "Solar phosphor": ((0, 0, 0), (31, 13, 13), (115, 23, 61), (230, 53, 160),
                      (255, 74, 22), (255, 199, 21), (255, 255, 171), (255, 255, 250)),
    "Amber": ((0, 0, 0), (83, 19, 2), (241, 105, 8), (255, 230, 145), (255, 255, 238)),
    "Green": ((0, 0, 0), (3, 47, 30), (27, 162, 67), (171, 255, 155), (243, 255, 223)),
    "Ice blue": ((0, 0, 0), (19, 21, 82), (45, 94, 194), (145, 222, 255), (243, 255, 255)),
}


GRADIENT_STOPS = {
    "Neon": ("#060115", "#D625ED", "#64FFFA"),
    "Heat": ("#12031E", "#DF2403", "#FFF7A4"),
    "Steel": ("#02081C", "#537798", "#E6F5FF"),
    "Sepia": ("#110B09", "#9B5F38", "#F9E6BC"),
    "Spectrum": ("#050926", "#4D13A9", "#17B2DC", "#6CF459", "#FF952B", "#FFF8CD"),
}


def history_frames(settings, fps):
    return min(96, max(2, round(settings.trail_duration*fps/1000)+1)) if settings.trail_duration else CRT_TAPS


class CRTFrames:
    def __init__(self, length=CRT_TAPS):
        self.frames = deque(maxlen=length)
        self.signature = None

    def clear(self):
        self.frames.clear()
        self.signature = None

    def push(self, frame, settings=None, tracks=(), track_size=None):
        h, w = frame.shape[:2]
        scale = min(1., 448/max(w, h))
        size = max(1, round(w*scale)), max(1, round(h*scale))
        small = cv2.resize(frame, size, interpolation=cv2.INTER_AREA) if scale < 1 else frame
        signature = cv2.resize(small, (24, 16), interpolation=cv2.INTER_AREA)
        if self.signature is not None:
            distance = cv2.absdiff(signature, self.signature).max(axis=2)
            if distance.mean() > 48 and np.mean(distance > 37) > .57:
                self.clear()
        self.signature = signature
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        mask = selection_mask(gray, settings, tracks, track_size or (w, h)) if settings and settings.selective else None
        self.frames.append(gray if mask is None else cv2.multiply(gray, mask, scale=1/255))

    def ghost(self, settings, motion, fps):
        current = self.frames[-1]
        if not settings.persistence or len(self.frames) < 2:
            return np.zeros_like(current)
        trail = np.zeros_like(current)
        decay = .49 + .49*settings.persistence/100
        gain = settings.persistence/100
        history = tuple(reversed(self.frames))
        smooth = motion.smooth/100
        if settings.trail_duration:
            decay = decay ** (11/max(1, self.frames.maxlen-1))
        for age in trail_ages(len(history), fps, motion.rate)[1:]:
            slot = int(age)
            fade = gain*decay**age
            sample = history[slot]
            if smooth or age != slot:
                ahead = min(len(history)-1, slot+1)
                fraction = (age-slot)*(1-smooth*.4)
                sample = cv2.addWeighted(sample, 1-fraction-.32*smooth,
                                         history[ahead], fraction+.32*smooth, 0)
                if slot > 1 and smooth:
                    sample = cv2.addWeighted(sample, 1-.28*smooth, history[slot-1], .28*smooth, 0)
            cv2.max(trail, cv2.convertScaleAbs(sample, alpha=fade), dst=trail)
        return trail


@lru_cache(maxsize=6)
def palette_lut(name):
    stops = np.array(PALETTES[name], dtype=np.float32)[:, ::-1]
    return np.uint8(np.column_stack([np.interp(np.arange(256), np.linspace(0, 255, len(stops)), channel)
                                     for channel in stops.T]))


@lru_cache(maxsize=24)
def gradient_lut(name, midpoint, custom):
    colors = np.float32([tuple(bytes.fromhex(color[1:])[::-1])
                        for color in (custom if name=="Custom" else GRADIENT_STOPS[name])])
    positions = np.linspace(0, 1, len(colors))
    pivot = midpoint/100
    stops = np.where(positions <= .5, 2*pivot*positions, pivot + 2*(1-pivot)*(positions-.5))
    return np.uint8(np.rint(np.column_stack([np.interp(np.linspace(0,1,256), stops, channel)
                                             for channel in colors.T])))


@lru_cache(maxsize=8)
def phosphor_gate(threshold, contrast, exposure):
    cutoff = threshold/100
    x = (np.arange(256, dtype=np.float32)/255-cutoff)/max(.05, 1-cutoff)
    x = np.maximum(x, 0)**(1.5*100/contrast)
    return np.uint8(np.clip(x*exposure*2.55, 0, 255))


@lru_cache(maxsize=8)
def edge_falloff(w, h):
    y, x = np.ogrid[-1:1:h*1j, -1:1:w*1j]
    return np.float32(np.minimum(1., (x*x+y*y)*.47))


def smear(field, distance, angle, smooth=0):
    if distance <= 1:
        return field
    h, w = field.shape
    rotation = cv2.getRotationMatrix2D((w/2, h/2), angle, 1)
    if angle:
        field = cv2.warpAffine(field, rotation, (w,h), borderMode=cv2.BORDER_REPLICATE)
    if smooth:
        kernel = np.linspace(1-.98*smooth/100, 1, distance, dtype=np.float32)
        field = cv2.filter2D(field, -1, (kernel/kernel.sum())[None], anchor=(distance-1, 0))
    else:
        field = cv2.blur(field, (distance, 1), anchor=(distance-1, 0))
    return cv2.warpAffine(field, cv2.invertAffineTransform(rotation), (w,h),
                          borderMode=cv2.BORDER_REPLICATE) if angle else field


def selection_mask(gray, spec, tracks, track_size):
    h, w = gray.shape
    mode = spec.selection
    threshold = spec.selection_level/100
    if mode == "Outlines":
        high = max(8, round(threshold*275))
        mask = cv2.Canny(gray, high*.46, high)
        reach = max(1, round(spec.selection_range*min(w,h)/1200))
        mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*reach+1, 2*reach+1)))
        alpha = mask.astype(np.float32)/255
    elif mode == "Tracked details":
        mask = np.zeros_like(gray)
        scale = np.float32((w,h))/np.float32(track_size)
        for _, center, radius, _, extent in tracks:
            axes = np.maximum(2, np.maximum(extent*.5, radius*.4)*scale*spec.track_area/100)
            cv2.ellipse(mask, tuple(np.rint(center*scale).astype(int)), tuple(np.rint(axes).astype(int)),
                        0, 0, 360, 255, -1, cv2.LINE_AA)
        alpha = mask.astype(np.float32)/255
    elif mode == "Whole frame":
        alpha = np.ones(gray.shape, np.float32)
    else:
        level = gray.astype(np.float32)/255
        width = max(.015, spec.selection_range/250)
        distance = {"Highlights": level-threshold, "Shadows": threshold-level,
                    "Midtones": width-np.abs(level-threshold)}[mode]
        alpha = np.clip(distance/max(.035, width*.48)+.5, 0, 1)
    if spec.depth_cue != "Off":
        if spec.depth_cue == "Ground perspective":
            depth = np.linspace(1, 0, h, dtype=np.float32)[:, None]
        elif spec.depth_cue == "Center focus":
            depth = edge_falloff(w, h)
        else:
            local = cv2.absdiff(gray, cv2.GaussianBlur(gray,(0, 0), 3)).astype(np.float32)
            depth = 1-np.clip(cv2.blur(local, (13,13))/21, 0, 1)
        band = spec.depth_range/100
        alpha *= np.clip((band-np.abs(depth-spec.depth/100))/max(.04, band*.45), 0, 1)
    if spec.selection_feather:
        alpha = cv2.GaussianBlur(alpha, (0,0), max(.25, spec.selection_feather*min(w,h)/2100))
    return np.uint8(np.rint(alpha*255))


def render_crt(frame, look, history, index, fps, tracks=(), sample=None):
    spec = look.crt
    h, w = frame.shape[:2]
    scale = min(1., 960/max(w,h))
    size = max(1,round(w*scale)), max(1,round(h*scale))
    source = cv2.resize(frame, size, interpolation=cv2.INTER_AREA) if scale < 1 else frame
    width, height = size
    tones = source if sample is None else cv2.resize(sample, size, interpolation=cv2.INTER_AREA) if scale < 1 else sample
    gray = cv2.cvtColor(tones, cv2.COLOR_BGR2GRAY)
    gate = phosphor_gate(spec.threshold, spec.contrast, spec.exposure)
    mask = selection_mask(gray, spec, tracks, (w,h)) if spec.selective else None
    core = cv2.LUT(gray, gate)
    if mask is not None:
        core = cv2.multiply(core, mask, scale=1/255)
    if history is not None and history.frames and spec.persistence:
        trail_gate = phosphor_gate(max(0, spec.threshold-9), spec.contrast, spec.exposure)
        trails = cv2.LUT(history.ghost(spec, look.trail_art, fps), trail_gate)
        trails = cv2.resize(trails, size, interpolation=cv2.INTER_LINEAR)
    else:
        trails = np.zeros_like(core)
    halo = cv2.max(core, trails)
    if spec.streak and spec.length:
        length = max(2, round(width * spec.length / 560))
        direction = smear(halo, length, spec.angle, look.trail_art.smooth)
        halo = cv2.addWeighted(halo, .64, direction, spec.streak/100, 0)
    sigma = max(.45, spec.radius*min(size)/540)
    if spec.bloom:
        spread = cv2.GaussianBlur(halo, (0, 0), sigma)
        halo = cv2.addWeighted(halo, .65, spread, spec.bloom/78, 0)
    drive = cv2.max(core, cv2.addWeighted(core, .18, halo, .93, 0))
    if spec.palette == "Source color":
        emissive = cv2.multiply(source, cv2.merge((drive, drive, drive)), scale=1/167)
    else:
        emissive = palette_lut(spec.palette)[drive]
    if spec.gradient != "Off" and spec.gradient_amount:
        inputs = drive if spec.gradient_source == "Phosphor drive" else gray
        mapped = gradient_lut(spec.gradient, spec.gradient_midpoint,
                              (spec.gradient_low, spec.gradient_mid, spec.gradient_high))[inputs]
        amount = spec.gradient_amount/100
        emissive = mapped if amount == 1 else cv2.addWeighted(emissive, 1-amount, mapped, amount, 0)
    image = cv2.addWeighted(source, spec.backdrop/100, emissive, 1, 0)
    if spec.rgb_split:
        offset = max(1, round(spec.rgb_split*min(size)/640))
        blue, green, red = cv2.split(image)
        x = np.arange(width)
        image = cv2.merge((blue[:, np.minimum(x+offset,width-1)], green, red[:, np.maximum(x-offset,0)]))
    clock = index / max(1, fps) * look.animation_speed / 100
    rng = np.random.default_rng(int(clock*30) ^ 48731)
    if spec.specks:
        count = max(1, round(width*height/5200*spec.specks/30))
        x = rng.integers(0, width, count)
        y = rng.integers(0, height, count)
        image[y, x] = np.maximum(image[y, x], rng.integers(38, 170, (count,3),dtype=np.uint8))
    if spec.scanlines:
        pitch = max(2, round(spec.pitch*min(size)/480))
        rows = (np.arange(height) + int(clock*14)) % pitch == pitch-1
        image[rows] = cv2.convertScaleAbs(image[rows], alpha=1-spec.scanlines*.008) if rows.any() else image[rows]
    if spec.mask:
        for channel in range(3):
            other = np.arange(width) % 3 != channel
            image[:,other,channel] = np.uint8(image[:,other,channel]*(1-spec.mask*.004))
    if spec.grain or spec.vignette:
        field = image.astype(np.float32)
        if spec.vignette:
            field *= (1-edge_falloff(width,height)*spec.vignette/100)[:, :, None]
        if spec.grain:
            field += rng.uniform(-spec.grain*.12, spec.grain*.12, (height, width, 1)).astype(np.float32)
        image = np.uint8(np.clip(field, 0, 255))
    if spec.jitter:
        shift = round(np.sin(clock*19.1) * spec.jitter * min(size)/540)
        if shift:
            image = cv2.warpAffine(image, np.float32(((1,0,shift),(0,1,0))), size,
                                   borderMode=cv2.BORDER_REPLICATE)
    if mask is not None:
        if spec.spill:
            mask = cv2.max(mask, cv2.convertScaleAbs(halo, alpha=spec.spill/70))
        alpha = cv2.resize(mask, (w,h), interpolation=cv2.INTER_LINEAR).astype(np.float32)/255
        if scale < 1:
            image = cv2.resize(image, (w,h), interpolation=cv2.INTER_LINEAR)
        return blend_region(frame, image, alpha)
    return cv2.resize(image, (w,h), interpolation=cv2.INTER_LINEAR) if scale < 1 else image
