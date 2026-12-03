"""Offline recurrent person matting and edge-aware isolation."""

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

MODEL = Path(__file__).resolve().parent / "nexus_models" / "rvm_mobilenetv3_fp32.onnx"
STATE_INPUTS = ("r1i", "r2i", "r3i", "r4i")
OUTPUTS = ("pha", "r1o", "r2o", "r3o", "r4o")
MATTING_PREROLL = 10


@lru_cache(maxsize=1)
def model_session():
    if not MODEL.is_file():
        raise ValueError("The offline person isolation model is missing from this Nexus installation.")
    try:
        import onnxruntime as ort
    except ImportError as error:
        raise ValueError("The offline person isolation runtime is missing from this Nexus installation.") from error
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    options.inter_op_num_threads = 1
    options.enable_mem_pattern = False
    return ort.InferenceSession(str(MODEL), sess_options=options, providers=["CPUExecutionProvider"])


class PersonMatte:
    def __init__(self, edge):
        self.edge = edge
        self.session = model_session()
        self.reset()

    def reset(self):
        self.state = (np.zeros((1, 1, 1, 1), np.float32),)*4
        self.signature = self.alpha = self.guide = None

    def push(self, frame):
        h, w = frame.shape[:2]
        scale = min(1., self.edge/max(w, h))
        size = max(16, round(w*scale)), max(16, round(h*scale))
        small = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
        signature = cv2.resize(small, (24, 16), interpolation=cv2.INTER_AREA)
        if self.guide is not None:
            difference = cv2.absdiff(signature, self.signature).max(axis=2)
            if small.shape[:2] != self.guide.shape or np.mean(difference > 41) > .66:
                self.reset()
        rgb = np.ascontiguousarray(small[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32)/255
        feeds = dict(zip(STATE_INPUTS, self.state))
        feeds.update(src=rgb, downsample_ratio=np.float32([min(1., 256/max(size))]))
        alpha, *self.state = self.session.run(OUTPUTS, feeds)
        self.signature = signature
        self.alpha = alpha[0, 0]
        self.guide = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)/255

    def mask(self, source, settings):
        alpha = self.alpha
        if alpha is None:
            return None
        guide = self.guide
        if settings.edge:
            width = min(25, 2*round(abs(settings.edge)*min(alpha.shape)/450)+1)
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (width, width))
            operation = cv2.dilate if settings.edge > 0 else cv2.erode
            alpha = operation(alpha, kernel)
        if settings.feather:
            sigma = max(.15, settings.feather*min(alpha.shape)/540)
            alpha = cv2.GaussianBlur(alpha, (0, 0), sigma)
        h, w = source.shape[:2]
        inner_edge = min(max(h, w), 1080)
        fraction = inner_edge/max(h, w)
        size = max(1, round(w*fraction)), max(1, round(h*fraction))
        if size != alpha.shape[::-1] and settings.refine:
            # Transfer edges from the guide only near soft alpha boundaries.
            blur = lambda field: cv2.boxFilter(field, -1, (5, 5))
            mean = blur(guide)
            mean_alpha = blur(alpha)
            slope = (blur(guide*alpha)-mean*mean_alpha)/(blur(guide*guide)-mean*mean+.008)
            intercept = mean_alpha-slope*mean
            reduced = cv2.resize(source, size, interpolation=cv2.INTER_AREA) if size != (w, h) else source
            gray = cv2.cvtColor(reduced, cv2.COLOR_BGR2GRAY).astype(np.float32)/255
            refined = cv2.resize(blur(slope), size)*gray + cv2.resize(blur(intercept), size)
            scaled = cv2.resize(alpha, size)
            weight = np.clip(scaled*(1-scaled)*5, 0, 1) * settings.refine/100
            alpha = scaled + (refined-scaled)*weight
        alpha = cv2.resize(alpha, (w, h), interpolation=cv2.INTER_LINEAR)
        return np.clip(alpha + settings.bias/100, 0, 1)


def blend_region(clean, styled, alpha):
    if alpha is None:
        return clean
    mask = np.uint8(np.rint(np.clip(alpha, 0, 1)*255))
    if hasattr(cv2, "blendLinear"):
        foreground = mask.astype(np.float32)/255
        return cv2.blendLinear(styled, clean, foreground, 1-foreground)
    return np.uint8(np.rint(clean + (styled.astype(np.float32)-clean)*alpha[:, :, None]))


def finish_isolation(clean, frame, alpha, settings):
    if alpha is None:
        return frame
    if settings.scope == "Subject only":
        frame = blend_region(clean, frame, alpha)
    elif settings.scope == "Background only":
        frame = blend_region(clean, frame, 1-alpha)
    if settings.output == "Composite":
        return frame
    if settings.output == "Matte view":
        return cv2.cvtColor(np.uint8(np.rint(alpha*255)), cv2.COLOR_GRAY2BGR)
    if settings.output == "Background cutout":
        alpha = 1-alpha
    background = np.empty_like(frame)
    background[:] = tuple(bytes.fromhex(settings.fill[1:])[::-1])
    return blend_region(background, frame, alpha)
