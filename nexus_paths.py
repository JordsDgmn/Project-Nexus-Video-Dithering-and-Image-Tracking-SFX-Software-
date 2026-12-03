"""Antialiased paths and deterministic animation for line art."""

import math

import cv2
import numpy as np


def keep_path(identity, density):
    """Keep a stable subset as the density slider moves."""
    if density == 100:
        return True
    mixed = (int(identity) * 0x9E3779B1) & 0xFFFFFFFF
    mixed ^= mixed >> 16
    return mixed % 100 < density


def rectangle(image, first, last, tint, width):
    x, y = first
    right, bottom = last
    stroke(image, ((x, y), (right, y), (right, bottom), (x, bottom)),
           tint, width, closed=True)


def ellipse(image, center, axes, tint, width):
    angles = np.linspace(0, 2*np.pi, 36, endpoint=False)
    points = np.column_stack((np.cos(angles), np.sin(angles))) * axes + center
    stroke(image, points, tint, width, closed=True)


def stroke(image, points, tint, width, opacity=1., closed=False):
    if len(points) < 2 or width <= 0 or opacity <= 0:
        return
    points = np.asarray(points, dtype=np.float32)
    thick = math.ceil(width)
    if width == thick and opacity == 1:
        xy = np.rint(points * 16).astype(np.int32)
        cv2.polylines(image, [xy], closed, tint, thick, cv2.LINE_AA, shift=4)
        return
    h, w = image.shape[:2]
    pad = thick + 2
    left, top = np.floor(np.min(points, axis=0)).astype(int) - pad
    right, bottom = np.ceil(np.max(points, axis=0)).astype(int) + pad + 1
    left, top, right, bottom = max(0, left), max(0, top), min(w, right), min(h, bottom)
    if right <= left or bottom <= top:
        return
    xy = np.rint((points - (left, top)) * 16).astype(np.int32)
    roi = image[top:bottom, left:right]
    active = np.zeros(roi.shape[:2], np.uint8)
    cv2.polylines(active, [xy], closed, 255, thick, cv2.LINE_AA, shift=4)
    rows, cols = np.nonzero(active)
    mix = active[rows, cols].astype(np.float32) * (opacity * width / (255*thick))
    if image.ndim == 3:
        mix = mix[:, None]
    rgb = roi[rows, cols]
    roi[rows, cols] = np.uint8(np.rint(rgb + (np.float32(tint) - rgb) * mix))


def sample_path(points, count, closed=False):
    points = np.asarray(points, dtype=np.float32)
    if closed:
        points = np.vstack((points, points[0]))
    progress = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    positions = np.linspace(0, progress[-1], count)
    return (np.column_stack([np.interp(positions, progress, points[:, i]) for i in range(2)]),
            progress[-1])


def trail_ages(length, fps, rate):
    if length < 2:
        return np.zeros(length)
    stride = max(1., fps/rate) if rate else 1.
    ages = np.arange(0, length-1, stride)
    return np.r_[ages, length-1]


def round_path(points, smooth, closed=False):
    if not smooth or len(points) < 3:
        return points
    result = np.asarray(points, dtype=np.float32).copy()
    strength = .45*smooth/100
    for _ in range(3):
        if closed:
            result += ((np.roll(result, 1, axis=0)+np.roll(result, -1, axis=0))*.5-result)*strength
        else:
            result[1:-1] += ((result[:-2]+result[2:])*.5-result[1:-1])*strength
    return result


def motion_trail(points, fps, settings):
    if settings.rate:
        ages = (len(points)-1)-trail_ages(len(points), fps, settings.rate)[::-1]
        timeline = np.arange(len(points))
        points = np.column_stack([np.interp(ages, timeline, channel) for channel in np.asarray(points).T])
    return round_path(points, settings.smooth)


def paint_profile(image, xy, tint, width, opacity, profile, amount, spacing, fill,
                  phase=0., lights=None, colors=None, closed=False, gapped=False):
    if profile == "Even" and lights is None and colors is None and not gapped:
        stroke(image, xy, tint, width, opacity, closed=closed)
        return
    total = np.linalg.norm(np.diff(xy, axis=0), axis=1).sum()
    n = int(np.clip(total / max(3., spacing*.5), 9, 48))
    if lights is not None or colors is not None:
        n = len(lights) if lights is not None else len(colors)
    points, length = sample_path(xy, n+1, closed=closed)
    progress = (np.arange(n)+.5)/n
    amount /= 100
    period = max(1, round(length/max(3, spacing)))
    wave = .5+.5*np.sin(progress*math.tau*period+phase)
    weights = np.ones(n)
    gain = np.ones(n)
    if profile == "Tapered":
        weights = 1-amount + amount*(.18+.82*progress**.85)
    elif profile == "Variable width":
        weights = 1+amount*(1.7*wave-.68)
    elif profile == "Comet":
        weights = 1-amount*.65+amount*.85*progress
        gain = 1-amount+amount*progress**1.65
    if lights is not None:
        gain *= lights
    if profile == "Twin rail":
        edge = np.diff(points, axis=0)
        normals = np.column_stack((-edge[:, 1], edge[:, 0]))
        normals /= np.maximum(np.linalg.norm(normals, axis=1)[:, None], .001)
        normals = np.vstack((normals[:1], .5*(normals[:-1]+normals[1:]), normals[-1:]))
        offset = normals * max(1., width*(.7+amount*2))
        if lights is None and colors is None and not gapped:
            stroke(image, points+offset, tint, width*.65, opacity)
            stroke(image, points-offset, tint, width*.65, opacity)
            return
    for j, (p, q) in enumerate(zip(points, points[1:])):
        color = tint if colors is None else tuple(map(int, colors[j]))
        strength = opacity*gain[j]
        if gapped and (progress[j]*max(1,period//2) - phase*.19) % 1 > fill/100:
            continue
        if profile == "Slit":
            slit = (1-fill/100)*.5
            stroke(image, (p+(q-p)*slit, q-(q-p)*slit), color, width, strength)
        elif profile == "Dotted":
            middle = (p+q)/2
            dot = (q-p)*min(.16, width/max(1., np.linalg.norm(q-p))*.3)
            stroke(image, (middle-dot, middle+dot), color, width, strength)
        elif profile == "Twin rail":
            stroke(image, (p+offset[j], q+offset[j+1]), color, width*.65, strength)
            stroke(image, (p-offset[j], q-offset[j+1]), color, width*.65, strength)
        else:
            stroke(image, (p,q), color, width*weights[j], strength)


def vector_heads(image, xy, tint, width, opacity, design):
    if design.heads == "None":
        return
    points, length = sample_path(xy, 81)
    if length < 1:
        return
    threshold = design.head_position/100
    if design.heads == "Repeating":
        positions = [(x, 1) for x in np.linspace(threshold/design.head_count, threshold, design.head_count)]
    elif design.heads == "Both ends":
        positions = ((1-threshold, -1), (threshold, 1))
    elif design.heads == "Start":
        positions = ((1-threshold, -1),)
    else:
        positions = ((threshold, 1),)
    arm = min(85, max(1.5, length*design.head_size/100))
    if design.heads == "Repeating":
        arm = min(arm, length*threshold/design.head_count*.64)
    for frac, direction in positions:
        i = int(np.clip(round(frac*80), 0, 80))
        tip = points[i]
        axis = points[min(i+1,80)]-points[max(i-1,0)]
        axis *= direction*(-1 if design.reverse else 1)/max(.00001, np.linalg.norm(axis))
        cross = np.array((-axis[1], axis[0]))*arm*design.head_width/100
        heel = tip-axis*arm
        if design.tip_style == "Chevron":
            tip = tip-axis*arm*.13
        stroke(image, (heel+cross, tip, heel-cross), tint, width, opacity)
        if design.tip_style == "Barbed":
            stroke(image, (heel+cross, tip-axis*arm*.46, heel-cross), tint, width*.74, opacity)


def animated_path(image, start, end, tint, width, cfg, phase, identity, arrow=False, density=100,
                  fixed_width=False, design=None):
    points = np.asarray((start, end), np.float32)
    origin, target = points
    vec = target - origin
    length = float(np.linalg.norm(vec))
    if length < 1.5:
        return
    unit = vec / length
    normal = np.float32((-unit[1], unit[0]))
    t = np.linspace(0, 1, cfg.vertices, dtype=np.float32)
    amount = cfg.path_amount / 100
    beat = (0 if cfg.path_motion == "Static" else phase) + identity*.618
    wave = .5 + .5*math.sin(beat)
    path = cfg.path_motion
    reach = 1.
    active = 1.
    if path == "Pulse":
        active = 1 - amount*(1-wave)
    elif path == "Stretch":
        reach = 1 + amount*(wave-.5)
    elif path == "Glitch":
        reach = 1 + amount*.5*math.sin(math.floor(beat*2.3)*2.4 + identity)
    xy = origin + t[:, None]*vec*reach
    geometry = cfg.line_style if design is None or design.geometry == "Automatic" else design.geometry
    if geometry == "Curved" or path in ("Sway", "Glitch"):
        bend = cfg.path_bend/100 * length * .28
        if path == "Sway":
            sway = np.sin(beat + t*4.2)
        elif path == "Glitch":
            sway = np.sin(np.arange(len(t))*2.39 + math.floor(beat*3.7))
        else:
            sway = 1.
        xy += (bend * np.sin(np.pi*t) * sway)[:, None] * normal
    elif geometry == "Step":
        xy = np.vstack((origin, (xy[-1, 0], origin[1]), xy[-1]))
    if design is not None and design.profile != "Even":
        paint_profile(image, xy, tint, width, active, design.profile, design.profile_amount,
                      design.spacing, design.fill, beat, gapped=path == "Traveling dash" or geometry == "Dashed")
    elif path == "Traveling dash" or geometry == "Dashed":
        seq = np.arange(len(xy)-1)
        for j in seq[((seq/len(xy) - beat*.22) % 1) < .53]:
            stroke(image, xy[j:j+2], tint, width, active)
    else:
        stroke(image, xy, tint, width, active)
    if design is not None:
        vector_heads(image, xy, tint, width, active, design)
    elif arrow:
        tip = xy[-1]
        axis = xy[-1] - xy[-2]
        norm = max(1e-5, float(np.linalg.norm(axis)))
        axis = axis / norm
        cross = np.float32((-axis[1], axis[0]))
        arm = min(13, max(2., length*.22))
        stroke(image, np.array((tip-axis*arm+cross*arm*.53, tip, tip-axis*arm-cross*arm*.53)),
               tint, width, active)
    for j in range(cfg.branches):
        if not keep_path(identity*127 + j + 31, density):
            continue
        fraction = (j+1)/(cfg.branches+1)
        root = xy[min(len(xy)-1, round(fraction*(len(xy)-1)))]
        slant = -1 if (j+identity) % 2 else 1
        branch = length*(.12+.17*cfg.path_bend/100)
        end = root + unit*branch*(.55+.45*wave) + normal*slant*branch*(.42+.40*wave)
        stroke(image, np.array((root, end)), tint, width if fixed_width else width*.78, active*(.50+.5*wave))
