"""Antialiased paths and deterministic animation for line art."""

import math

import cv2
import numpy as np


def stroke(image, points, tint, width, opacity=1., closed=False):
    if len(points) < 2 or width <= 0 or opacity <= 0:
        return
    thick = math.ceil(width)
    h, w = image.shape[:2]
    pad = thick + 2
    left, top = np.floor(np.min(points, axis=0)).astype(int) - pad
    right, bottom = np.ceil(np.max(points, axis=0)).astype(int) + pad + 1
    left, top, right, bottom = max(0, left), max(0, top), min(w, right), min(h, bottom)
    if right <= left or bottom <= top:
        return
    xy = np.rint((points - (left, top)) * 16).astype(np.int32)
    roi = image[top:bottom, left:right]
    if width == thick and opacity == 1:
        cv2.polylines(roi, [xy], closed, tint, thick, cv2.LINE_AA, shift=4)
        return
    active = np.zeros(roi.shape[:2], np.uint8)
    cv2.polylines(active, [xy], closed, 255, thick, cv2.LINE_AA, shift=4)
    rows, cols = np.nonzero(active)
    mix = active[rows, cols, None].astype(np.float32) * (opacity * width / (255*thick))
    rgb = roi[rows, cols]
    roi[rows, cols] = np.uint8(np.rint(rgb + (np.float32(tint) - rgb) * mix))


def animated_path(image, start, end, tint, width, cfg, phase, identity, arrow=False):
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
    if cfg.line_style == "Curved" or path in ("Sway", "Glitch"):
        bend = cfg.path_bend/100 * length * .28
        if path == "Sway":
            sway = np.sin(beat + t*4.2)
        elif path == "Glitch":
            sway = np.sin(np.arange(len(t))*2.39 + math.floor(beat*3.7))
        else:
            sway = 1.
        xy += (bend * np.sin(np.pi*t) * sway)[:, None] * normal
    elif cfg.line_style == "Step":
        xy = np.vstack((origin, (xy[-1, 0], origin[1]), xy[-1]))
    if path == "Traveling dash" or cfg.line_style == "Dashed":
        seq = np.arange(len(xy)-1)
        for j in seq[((seq/len(xy) - beat*.22) % 1) < .53]:
            stroke(image, xy[j:j+2], tint, width, active)
    else:
        stroke(image, xy, tint, width, active)
    if arrow:
        tip = xy[-1]
        axis = xy[-1] - xy[-2]
        norm = max(1e-5, float(np.linalg.norm(axis)))
        axis = axis / norm
        cross = np.float32((-axis[1], axis[0]))
        arm = min(13, max(2., length*.22))
        stroke(image, np.array((tip-axis*arm+cross*arm*.53, tip, tip-axis*arm-cross*arm*.53)),
               tint, width, active)
    for j in range(cfg.branches):
        fraction = (j+1)/(cfg.branches+1)
        root = xy[min(len(xy)-1, round(fraction*(len(xy)-1)))]
        slant = -1 if (j+identity) % 2 else 1
        branch = length*(.12+.17*cfg.path_bend/100)
        end = root + unit*branch*(.55+.45*wave) + normal*slant*branch*(.42+.40*wave)
        stroke(image, np.array((root, end)), tint, width*.78, active*(.50+.5*wave))
