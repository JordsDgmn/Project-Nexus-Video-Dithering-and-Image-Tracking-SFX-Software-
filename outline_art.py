"""Offline contour selection and animated outline drawing."""

import math

import cv2
import numpy as np

from ascii_art import bayer
from nexus_paths import keep_path, paint_profile, round_path, sample_path, stroke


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


def move_contour(xy, options, phase, unit):
    if options.smooth:
        for _ in range(options.smooth):
            xy = (np.roll(xy, 1, axis=0) + 2*xy + np.roll(xy, -1, axis=0))/4
    motion = options.motion
    if motion == "As drawn" or not options.motion_amount:
        return xy, True
    amount = options.motion_amount/100
    if motion == "Breath":
        center = xy.mean(axis=0)
        return center+(xy-center)*(1+.16*amount*np.sin(phase)), True
    if motion == "Drift":
        return xy + np.float32((np.cos(phase),np.sin(phase*.73)))*amount*26*unit, True
    if motion == "Trace on":
        samples, _ = sample_path(xy, min(180, max(12,len(xy))), closed=True)
        fraction = ((phase/math.tau) % 1)
        return samples[:max(2, round(len(samples)*(1-amount+amount*(.08+.92*fraction))))], False
    tangent = np.roll(xy,-1,axis=0)-np.roll(xy,1,axis=0)
    norm = np.column_stack((-tangent[:,1],tangent[:,0]))
    norm /= np.maximum(.01,np.linalg.norm(norm,axis=1))[:,None]
    p = np.arange(len(xy))/max(1,len(xy))
    beat = phase if motion == "Ripple" else math.floor(phase*2.7)*2.17
    wave = np.sin(p*options.motion_scale*math.tau + beat)
    if motion == "Jitter":
        wave *= np.cos(p*options.motion_scale*8.7 - 1.3*beat)
    return xy + norm*(wave*amount*23*unit)[:,None], True


def line_light(options, phase, positions):
    amount = options.light_amount/100
    mode = options.light_motion
    if mode == "Steady" or not amount:
        return np.ones_like(positions), None
    travel = (positions*options.light_scale - phase/math.tau) % 1
    color = None
    if mode == "Pulse":
        wave = np.full_like(positions, .5+.5*np.sin(phase))
    elif mode == "Flicker":
        tick = math.floor(phase*2.85)
        wave = np.full_like(positions, .5+.5*np.sin(tick*19.71))
    elif mode == "Chase":
        wave = (.5+.5*np.cos(travel*math.tau))**3
    elif mode == "Spark":
        wave = np.exp(-((travel-.5)*15)**2)
    else:
        wave = .65+.35*np.cos(travel*math.tau)
        color = (.5+.5*np.sin(travel*math.tau))*amount
    gain = 1-amount + amount*wave
    return gain, color


def render_outline(frame, look, index, fps, paths=None):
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
    light_time = index / max(1, fps) * options.light_rate / 100 * look.animation_speed / 100
    spacing = max(2, round(options.spacing*unit))
    width = finish.pixels(max(.10, options.stroke/100 * unit))
    opacity = options.alpha/100
    style = options.style
    accent = np.float32(tuple(bytes.fromhex(options.light_color[1:])[::-1]))
    color_main = np.float32(tint)
    ink = np.zeros((h, w), np.uint8) if style == "Dither" else None
    if paths is None:
        paths = ((identity, points, 1.) for identity,points in enumerate(detect_contours(frame, options)))
    for i, matches, visibility in paths:
        alpha = opacity*visibility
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
        if len(xy) < 2:
            continue
        xy, closed = move_contour(xy, options, phase, unit)
        lamp = light_time*4 + i*.713
        if style in ("ASCII", "Dots", "Dashed"):
            length = np.cumsum(np.r_[0., np.linalg.norm(np.diff(xy, axis=0), axis=1)])
            count = min(45, int(length[-1]/spacing)+1)
            stops = (np.arange(count)*spacing + (phase*spacing*.20)%spacing)
            starts = np.unique(np.minimum(len(xy)-1, np.searchsorted(length, stops)))
            progress = length[starts] / max(.01, length[-1])
            gain, color = line_light(options, lamp, progress)
            colors = np.uint8(color_main + (accent-color_main)*color[:,None]) if color is not None else None
            if style == "Dashed":
                for j, start in enumerate(starts):
                    end = min(len(xy)-1, np.searchsorted(length, length[start] + spacing*options.dash_fill/100))
                    ink_color = tint if colors is None else tuple(map(int, colors[j]))
                    stroke(image, xy[start:end+1], ink_color, width, alpha*gain[j])
            else:
                for j, start in enumerate(starts):
                    point = tuple(np.rint(xy[start]).astype(int))
                    value = (.70+.30*math.sin(phase+j*.7)) * alpha * gain[j]
                    ink_color = tint if colors is None else tuple(map(int, colors[j]))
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
                        cv2.circle(tile, local, max(1, round(width)), ink_color, -1, cv2.LINE_AA)
                    else:
                        char = options.glyphs[(j+i+int(time*4)) % len(options.glyphs)]
                        cv2.putText(tile, char, local, cv2.FONT_HERSHEY_PLAIN, font_size, ink_color, 1, cv2.LINE_AA)
                    cv2.addWeighted(tile, value, roi, 1-value, 0, dst=roi)
        elif ink is not None:
            ink_width = width if finish.width else max(1, round(width*2))
            if options.light_motion != "Steady" and options.light_amount:
                count = max(12, min(42, len(xy)))
                levels, _ = line_light(options, lamp, (np.arange(count)+.5)/count)
                paint_profile(ink, xy, 255, ink_width, 1, options.profile, options.profile_amount,
                              spacing, options.dash_fill, phase, lights=levels, closed=closed)
            elif finish.width or not closed or options.profile != "Even":
                paint_profile(ink, xy, 255, ink_width, 1, options.profile, options.profile_amount,
                              spacing, options.dash_fill, phase, closed=closed)
            else:
                cv2.polylines(ink, [np.rint(xy).astype(np.int32)], True, round(255*visibility), ink_width, cv2.LINE_AA)
        else:
            if style == "Echo":
                rate = look.trail_art.rate
                spacing_scale = np.clip(30/rate, .5, 3.) if rate else 1.
                echo_path = round_path(xy, look.trail_art.smooth, closed)
                shift = options.amplitude * unit * (.16+.10*math.sin(phase)) * spacing_scale
                for echo in range(1, options.echoes+1):
                    offset = np.float32((shift*echo, shift*echo*.46))
                    stroke(image, echo_path + offset, tint, width, alpha/(echo*3), closed=closed)
            levels, colors = None, None
            if options.light_motion != "Steady" and options.light_amount:
                if options.light_motion in ("Pulse", "Flicker"):
                    levels, _ = line_light(options, lamp, np.zeros(1))
                    opacity = alpha*levels[0]
                    levels = None
                else:
                    count = max(12, min(42, len(xy)))
                    levels, color = line_light(options, lamp, (np.arange(count)+.5)/count)
                    if color is not None:
                        colors = np.uint8(color_main + (accent-color_main)*color[:,None])
                    opacity = alpha
            else:
                opacity = alpha
            paint_profile(image, xy, tint, width, opacity, options.profile, options.profile_amount,
                          spacing, options.dash_fill, phase, lights=levels, colors=colors, closed=closed)
    if ink is not None:
        side = max(1, spacing//6)
        row = (np.arange(h)[:, None]//side + int(time*5)) % 4
        col = np.arange(w)//side % 4
        threshold = (.5 + bayer(4)[row, col]) < (.3+.25*math.sin(time*3))
        ys, xs = np.nonzero((ink > 0) & threshold)
        weight = ink[ys, xs, None].astype(np.float32) * (opacity/255)
        current = image[ys, xs]
        colors = color_main
        if options.light_motion == "Color sweep":
            _, hue = line_light(options, light_time*4, xs/max(1,w-1))
            if hue is not None:
                colors = color_main + (accent-color_main)*hue[:,None]
        image[ys, xs] = np.uint8(np.rint(current + (colors-current)*weight))
    return image
