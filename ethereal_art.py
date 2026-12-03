"""Soft colored halos around tracked people or faces."""

import cv2
import numpy as np

from nexus_paths import keep_path


def body_mask(mask, center, extent, silhouette):
    h, w = mask.shape
    x, y = map(float, center)
    rw, rh = (max(2, round(float(v))) for v in extent)
    if silhouette is None:
        cv2.ellipse(mask, (round(x), round(y)), (max(1,rw//2), max(1,rh//2)),
                    0, 0, 360, 255, -1, cv2.LINE_AA)
        return
    sphere = cv2.resize(silhouette, (rw,rh), interpolation=cv2.INTER_LINEAR)
    left, top = round(x-rw/2), round(y-rh/2)
    x0, x1, y0, y1 = max(0,left), min(w,left+rw), max(0,top), min(h,top+rh)
    if x0 < x1 and y0 < y1:
        roi = mask[y0:y1,x0:x1]
        cv2.max(roi, sphere[y0-top:y1-top,x0-left:x1-left], dst=roi)


def render_ethereal(frame, tracks, look, index, fps, mattes, stabilized=None):
    if not tracks:
        return frame
    spec = look.ethereal
    h, w = frame.shape[:2]
    ratio = min(1., 600/max(w,h))
    width, height = max(1,round(w*ratio)), max(1,round(h*ratio))
    small = cv2.resize(frame,(width,height),interpolation=cv2.INTER_AREA) if ratio < 1 else frame
    factors = np.float32((width/w,height/h))
    short = min(width,height)
    use_silhouette = spec.matte == "Body silhouette" and mattes is not None
    if stabilized is not None and use_silhouette:
        tracks = [track for track in tracks if track[0] in stabilized]
        if not tracks:
            return frame

    def mask_for(density):
        mask = np.zeros((height,width), np.uint8)
        for identity, center, _, _, extent in tracks:
            if not keep_path(identity, density):
                continue
            if stabilized is not None and use_silhouette:
                field = stabilized.get(identity)
                if field is not None:
                    cv2.max(mask, cv2.resize(field,(width,height),interpolation=cv2.INTER_LINEAR), dst=mask)
            else:
                silhouette = mattes.get(identity) if use_silhouette else None
                body_mask(mask, center*factors, extent*factors*(spec.spread/100), silhouette)
        return mask

    matte = mask_for(100)
    sigma = max(.4, spec.feather*short/540)
    interior = cv2.GaussianBlur(matte, (0,0), sigma).astype(np.float32)/255
    rim_width = look.finish.pixels(max(1, round(min(w,h)*.004)))
    edge_size = max(3, (round(2*rim_width*ratio)+1) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (edge_size,edge_size))
    edge = cv2.morphologyEx(matte, cv2.MORPH_GRADIENT, kernel)
    if look.finish.density < 100:
        edge = cv2.morphologyEx(mask_for(look.finish.density), cv2.MORPH_GRADIENT, kernel)
    edge = cv2.GaussianBlur(edge, (0,0), max(.55, sigma*.35)).astype(np.float32)/255
    cloud_sigma = max(.65, spec.radius*short/540)
    halo = cv2.GaussianBlur(matte, (0,0), cloud_sigma).astype(np.float32)/255
    light = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)/255
    time = index / max(1, fps) * look.animation_speed/100
    pulse = 1-spec.pulse/200+spec.pulse/200*np.cos(time*spec.rate/10)
    tint = np.float32(tuple(bytes.fromhex(look.tint[1:])[::-1]))/255
    accent = np.float32(tuple(bytes.fromhex(spec.secondary[1:])[::-1]))/255
    core = (edge*spec.rim + interior*spec.inner*(1-spec.highlight/100 + light*spec.highlight/100))/100
    spill = np.maximum(halo-interior*.48, 0)*spec.spill/100
    light_color = np.clip(core[:,:,None]*tint + spill[:,:,None]*accent,0,1)*spec.intensity*pulse/70
    texture = (1-spec.backdrop/100*(1-interior))
    base = np.float32(small)/255 * texture[:,:,None]
    if spec.blend == "Add":
        rendered = base + light_color
    elif spec.blend == "Tint":
        alpha = np.clip(np.maximum(core,spill)*spec.intensity/100,0,1)[:,:,None]
        rendered = base*(1-alpha) + alpha*np.clip(tint + spill[:,:,None]*accent, 0, 1)
    else:
        rendered = 1-(1-base)*(1-light_color)
    image = np.uint8(np.clip(rendered*255,0,255))
    if spec.particles and spec.intensity:
        motes = np.zeros_like(image)
        spark = tuple(map(int, (accent*.72+.28)*spec.intensity*1.9*pulse))
        for identity, center, _, _, extent in tracks:
            rng = np.random.default_rng(int(identity))
            count = max(1, spec.particles//4)
            angles = rng.uniform(0, 2*np.pi, count) + time*.21
            offsets = np.column_stack((np.cos(angles),np.sin(angles)))
            points = (center + offsets*extent*rng.uniform(.42,.72,(count,1))) * factors
            for x,y in np.rint(points).astype(int):
                cv2.circle(motes, (x,y), max(1,short//430), spark, -1, cv2.LINE_AA)
        cv2.add(image, motes, dst=image)
    if ratio < 1:
        delta = cv2.subtract(image, small, dtype=cv2.CV_16S)
        delta = cv2.resize(delta, (w,h), interpolation=cv2.INTER_LINEAR)
        return cv2.add(frame, delta, dtype=cv2.CV_8U)
    return image
