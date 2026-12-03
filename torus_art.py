"""Seeded filaments and floating motes on a deformable 3D torus."""

from functools import lru_cache
import math

import cv2
import numpy as np

from creative_settings import TORUS_PALETTES
from nexus_paths import keep_path, stroke


@lru_cache(maxsize=6)
def variation(seed):
    rng = np.random.default_rng(seed)
    return rng.random((100, 5)), rng.random((350, 4)), rng.uniform(0, math.tau, 16)


@lru_cache(maxsize=8)
def angles(samples):
    return np.linspace(0, math.tau, samples, endpoint=False)


def surface(u, cross, offset, noise, options, time, flow):
    swell = options.breathe / 100 * math.sin(time * 1.7) * .15
    warp = options.deform / 100
    lobe = np.sin(u * options.lobes + flow * .53 + noise[0]) if options.lobes else 0
    minor = (options.tube / 100) * (1 + .30*warp*lobe + swell) * (1 + offset)
    radial = 1 + .18*warp*lobe + minor*np.cos(cross)
    z = minor*np.sin(cross)*options.flatten/100 + .18*warp*np.cos(2*u + noise[1] - flow*.9)
    return radial*np.cos(u), radial*np.sin(u), z


def render_torus(frame, look, index, fps, tracks=()):
    options = look.torus
    h, w = frame.shape[:2]
    short = min(h, w)
    grain, motes, noise = variation(options.seed)
    time = index / max(1, fps) * look.animation_speed / 100
    tilt = math.radians(options.tilt) + math.sin(time*.44)*options.breathe*.002
    turn = math.radians(options.rotation) + time*options.spin*.015
    flow = time*options.flow/100
    twist = flow*1.9
    scale = short*.46*options.size/100 / (1 + options.tube/125)
    center = np.array((w*options.x/100, h*options.y/100))
    targets = sorted(tracks, key=lambda track: track[0])[:options.anchors] if options.anchor_mode == "Track points" else ()
    points = np.array([track[1] for track in targets], dtype=np.float32).reshape(-1, 2)
    if len(points):
        center += (np.median(points, axis=0)-center) * options.follow/100
    ct, st, cr, sr = math.cos(tilt), math.sin(tilt), math.cos(turn), math.sin(turn)

    def project(x, y, z):
        vertical, depth = y*ct-z*st, y*st+z*ct
        perspective = scale / np.maximum(.6, 1-depth*.18)
        points = np.stack((x*cr-vertical*sr, x*sr+vertical*cr), axis=-1)
        return points*perspective[..., None] + center, depth

    colors = TORUS_PALETTES[options.palette] or (look.tint,)
    palette = np.array([list(bytes.fromhex(color[1:])[::-1]) for color in colors])
    layer = np.zeros_like(frame)
    u = angles(6 * max(16, min(42, short//18)))
    ring, _ = project(np.cos(u), np.sin(u), np.zeros_like(u))
    bend = None
    if len(points) and options.track_pull:
        displacement = points[None, :, :] - ring[:, None, :]
        distance = np.linalg.norm(displacement, axis=2)
        weights = np.exp(-distance*distance / max(1., (scale*.95)**2))
        bend = np.sum(weights[:, :, None]*displacement, axis=1)/np.maximum(1., weights.sum(axis=1))[:, None]
        bend *= options.track_pull/100
    chosen = np.array([i for i in range(options.strands) if keep_path(i+501, look.finish.density)], dtype=int)
    width = look.finish.pixels(max(1, round(short/720)))
    weight = max(1, math.ceil(width))
    scatter = options.scatter / 100
    anchor = np.arange(options.strands) * math.tau / options.strands
    if options.layout == "Random":
        anchor = grain[:options.strands, 0] * math.tau
    elif options.layout == "Clusters":
        sector = math.tau/options.groups
        anchor += ((grain[:options.strands, 0]-.5)*sector*.4 - (anchor % sector - sector/2)) * options.grouping/100

    if chosen.size:
        _, wave, flutter, radius, ink = grain[chosen].T[:, :, None]
        cross = (anchor[chosen, None] + u*options.twist + twist
                 + scatter*.64*np.sin(u*(2 + (wave*4).astype(int)) + noise[chosen % 16, None] - flow*(.55+flutter)))
        offset = scatter*((radius-.5)*1.25 + .2*np.sin(u*3 + flutter*math.tau))
        xy, z = project(*surface(u, cross, offset, noise, options, time, flow))
        if bend is not None:
            xy += bend
        xy = np.rint(xy*16).astype(np.int32)
        xy = np.concatenate((xy, xy[:, :1]), axis=1)
        stride = len(u)//6
        depth = z.reshape(len(chosen), 6, stride).mean(axis=2)
        color = palette[chosen * len(palette) // options.strands, None, :]
        gain = np.clip(.64 + depth*.32 + ink*.35, .22, 1.20) * width/weight
        colors = np.clip(color * gain[:, :, None], 0, 255).astype(int)
        for i in np.argsort(depth, axis=None):
            strand, segment = divmod(i, 6)
            start = segment*stride
            segment_points = xy[strand, start:start+stride+1]
            tint = tuple(map(int, colors[strand, segment]))
            cv2.polylines(layer, [segment_points], False, tint, weight, cv2.LINE_AA, shift=4)

    if options.tethers and len(points):
        if bend is not None:
            ring += bend
        tint = tuple(map(int, palette[-1]))
        for track, point in zip(targets, points):
            if not keep_path(track[0]*93 + 41, look.finish.density):
                continue
            nearest = ring[np.argmin(np.sum((ring-point)**2, axis=1))]
            delta = nearest-point
            control = (nearest+point)/2 + delta[::-1]*(.14, -.14)
            t = np.linspace(0, 1, 10)[:, None]
            path = (1-t)**2*point + 2*(1-t)*t*control + t*t*nearest
            stroke(layer, path, tint, width, options.tethers/100)
            cv2.circle(layer, tuple(np.rint(point).astype(int)), max(1, weight),
                       tuple(round(c*options.tethers/100) for c in tint), -1, cv2.LINE_AA)

    if options.particles:
        orbit, cross, distance, brightness = motes[:options.particles].T
        orbit = orbit*math.tau + time*options.flow*.002
        cross = cross*math.tau + twist
        points, depth = project(*surface(orbit, cross, (distance-.2)*scatter*2.6, noise, options, time, flow))
        for i, (point, z) in enumerate(zip(points, depth)):
            gain = min(1., (.35 + brightness[i]*.65) * (1 + z*.2))
            radius = max(1, round(short/660 * (brightness[i]+.45))) * options.particle_size/100
            coverage = min(1., radius/.7)**2
            color = tuple(map(int, palette[i % len(palette)]*gain*coverage))
            cv2.circle(layer, tuple(np.rint(point*32).astype(int)), max(1, round(radius*32)),
                       color, -1, cv2.LINE_AA, shift=5)
    return layer
