"""Offline contour selection and animated outline drawing."""

import math

import cv2
import numpy as np

from ascii_art import bayer
from nexus_paths import keep_path, stroke


def detect_contours(frame, spec):
    height, width = frame.shape[:2]
    scale = min(1., 630 / max(width, height))
    size = (max(1, round(width*scale)), max(1, round(height*scale)))
    pixels = cv2.resize(frame, size, interpolation=cv2.INTER_AREA) if scale < 1 else frame
    gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
    filtered = cv2.GaussianBlur(gray, (0, 0), spec.blur*.38) if spec.blur else gray
    threshold = 10 + round(2.05 * spec.threshold)
    dx = cv2.Sobel(filtered, cv2.CV_32F, 1, 0, ksize=3)
    dy = cv2.Sobel(filtered, cv2.CV_32F, 0, 1, ksize=3)
    energy = cv2.magnitude(dx, dy)
    if spec.detector == "Canny":
        mask = cv2.Canny(filtered, threshold*.46, threshold, L2gradient=True)
    elif spec.detector == "Sobel":
        mask = np.uint8(energy > threshold*1.5)*255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    elif spec.detector == "Laplacian":
        laplace = cv2.Laplacian(filtered, cv2.CV_32F, ksize=3)
        mask = np.uint8(abs(laplace) > threshold*1.7)*255
    else:
        chroma = pixels.max(axis=2) - pixels.min(axis=2)
        median = cv2.GaussianBlur(filtered, (0, 0), max(2, min(size)*.035))
        salient = cv2.addWeighted(cv2.absdiff(filtered, median), 1.65, chroma, .61, 0)
        mask = np.uint8(salient > threshold*.50)*255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    min_length = max(3, spec.length*.0016 * min(size))
    span = spec.depth_range / 100
    wanted = spec.depth / 100
    result = []
    for contour in contours:
        length = cv2.arcLength(contour, True)
        if length < min_length:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        xy = contour[:, 0]
        cx, cy = (x+w*.5)/size[0], (y+h*.5)/size[1]
        center = max(0., 1-math.hypot(cx-.5, cy-.51)*1.55)
        extent = min(1., math.sqrt(w*h)/min(size)*3.5)
        if spec.cues == "Ground perspective":
            depth = 1 - cy
        elif spec.cues == "Center subject":
            depth = 1 - (.77*center + .23*extent)
        else:
            contrast = min(1., float(energy[xy[:, 1], xy[:, 0]].mean()) / 310)
            depth = 1 - (.50*extent + .34*contrast + .16*center)
        distance = abs(depth - wanted)
        if distance <= span:
            importance = length * (1 if span >= 1 else 1-.48*distance/span)
            result.append((importance, xy))
    result = sorted(result, key=lambda item: item[0], reverse=True)[:spec.count]
    factors = np.float32((width/size[0], height/size[1]))
    return [xy[np.linspace(0, len(xy)-1, min(len(xy), 240), dtype=np.intp)] * factors for _, xy in result]


def render_outline(frame, look, index, fps):
    options = look.outline_art
    h, w = frame.shape[:2]
    short = min(h, w)
    unit = max(.5, short / 540)
    image = cv2.convertScaleAbs(frame, alpha=1-options.background/100)
    tint = tuple(bytes.fromhex(look.tint[1:])[::-1])
    finish = look.finish
    if not options.alpha or not finish.density:
        return image
    time = index / max(1, fps) * options.speed / 100 * look.animation_speed / 100
    spacing = max(2, round(options.spacing*unit))
    width = finish.pixels(max(.10, options.stroke/100 * unit))
    alpha = options.alpha/100
    style = options.style
    ink = np.zeros((h, w), np.uint8) if style == "Dither" else None
    for i, matches in enumerate(detect_contours(frame, options)):
        if ((i * 67) % 100) >= options.density or not keep_path(i+321, finish.density):
            continue
        xy = matches.copy()
        phase = time*4 + i*.713
        param = np.arange(len(xy), dtype=np.float32)
        if style in ("Wavy", "Erratic"):
            amplitude = options.amplitude*.34*unit
            p = np.floor(phase*2.5) if style == "Erratic" else phase
            xy += np.column_stack((np.sin(param * .41+p), np.cos(param*.37+p*1.13))) * amplitude
        if style == "Angular":
            xy = cv2.approxPolyDP(xy.astype(np.float32), max(1., spacing*.19), True)[:, 0]
        if style in ("ASCII", "Dots", "Dashed"):
            length = np.cumsum(np.r_[0., np.linalg.norm(np.diff(xy, axis=0), axis=1)])
            count = min(45, int(length[-1]/spacing)+1)
            stops = (np.arange(count)*spacing + (phase*spacing*.20)%spacing)
            starts = np.unique(np.minimum(len(xy)-1, np.searchsorted(length, stops)))
            if style == "Dashed":
                for start in starts:
                    end = min(len(xy)-1, np.searchsorted(length, length[start] + spacing*.52))
                    stroke(image, xy[start:end+1], tint, width, alpha)
            else:
                for j, start in enumerate(starts):
                    point = tuple(np.rint(xy[start]).astype(int))
                    value = (.70+.30*math.sin(phase+j*.7)) * alpha
                    # Render sparse marks within a small patch to retain opacity over footage.
                    px, py = point
                    font_size = max(.23, .45*unit)
                    border = max(6, round(13*unit))
                    left, top, right, bottom = max(0, px-border), max(0, py-border), min(w, px+border), min(h, py+border)
                    if right <= left or bottom <= top:
                        continue
                    roi = image[top:bottom, left:right]
                    tile = roi.copy()
                    local = (px-left, py-top)
                    if style == "Dots":
                        cv2.circle(tile, local, max(1, round(width)), tint, -1, cv2.LINE_AA)
                    else:
                        char = options.glyphs[(j+i+int(time*4)) % len(options.glyphs)]
                        cv2.putText(tile, char, local, cv2.FONT_HERSHEY_PLAIN, font_size, tint, 1, cv2.LINE_AA)
                    cv2.addWeighted(tile, value, roi, 1-value, 0, dst=roi)
        elif ink is not None:
            if finish.width:
                stroke(ink, xy, 255, width, closed=True)
            else:
                cv2.polylines(ink, [np.rint(xy).astype(np.int32)], True, 255, max(1, round(width*2)), cv2.LINE_AA)
        else:
            if style == "Echo":
                shift = options.amplitude * unit * (.16+.10*math.sin(phase))
                for echo in (1, 2):
                    offset = np.float32((shift*echo, shift*echo*.46))
                    stroke(image, xy + offset, tint, width, alpha/(echo*3), closed=True)
            stroke(image, xy, tint, width, alpha, closed=True)
    if ink is not None:
        side = max(1, spacing//6)
        row = (np.arange(h)[:, None]//side + int(time*5)) % 4
        col = np.arange(w)//side % 4
        threshold = (.5 + bayer(4)[row, col]) < (.3+.25*math.sin(time*3))
        ys, xs = np.nonzero((ink > 0) & threshold)
        weight = ink[ys, xs, None].astype(np.float32) * (alpha/255)
        current = image[ys, xs]
        image[ys, xs] = np.uint8(np.rint(current + (np.float32(tint)-current)*weight))
    return image
