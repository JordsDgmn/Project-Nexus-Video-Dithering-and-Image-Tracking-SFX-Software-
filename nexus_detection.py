"""Offline color masks and semantic detectors for scene graphics."""

from pathlib import Path

import cv2
import numpy as np

from nexus_models.mp_palmdet import MPPalmDet
from nexus_models.mp_persondet import MPPersonDet
from nexus_models.mp_pose import MPPose


HUES = {"Red": 0, "Orange": 30, "Yellow": 60, "Green": 120,
        "Cyan": 180, "Blue": 240, "Magenta": 300}
COLOR_BANDS = (*HUES, "Black (K)", "Custom hue")
COLOR_DETECTORS = ("Color regions", "Foliage (color estimate)")
CASCADE_DETECTORS = ("Faces", "Eyes", "Smiles", "Cat faces")
POSE_DETECTORS = ("Hands", "Feet", "People")
SEMANTIC_DETECTORS = (*CASCADE_DETECTORS, *POSE_DETECTORS)
ASSETS = Path(__file__).resolve().parent / "nexus_models"
CASCADES = {"Faces": "frontalface_default", "Eyes": "eye_tree_eyeglasses",
            "Smiles": "smile", "Cat faces": "frontalcatface_extended"}


def color_mask(image, settings):
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    if settings.detector == "Foliage (color estimate)":
        return cv2.inRange(hsv, (32, settings.saturation, settings.color_value), (91, 255, 255))
    if settings.color_band == "Black (K)":
        return cv2.inRange(hsv, (0, 0, 0), (179, 255, settings.color_value))
    hue = HUES.get(settings.color_band, settings.hue)
    center = hue // 2
    tolerance = (settings.hue_range + 1) // 2
    low, high = center-tolerance, center+tolerance
    floor = settings.saturation, settings.color_value
    mask = cv2.inRange(hsv, (max(0, low), *floor), (min(179, high), 255, 255))
    if low < 0:
        mask |= cv2.inRange(hsv, (180+low, *floor), (179, 255, 255))
    if high > 179:
        mask |= cv2.inRange(hsv, (0, *floor), (high-180, 255, 255))
    return mask


class PersonModel(MPPersonDet):
    def _postprocess(self, output_blob, original_shape, pad_bias):
        # OpenCV's graph engine can return scores before box coordinates.
        outputs = sorted(output_blob, key=lambda array: array.shape[-1], reverse=True)
        return super()._postprocess(outputs, original_shape, pad_bias)


class SemanticDetector:
    def __init__(self):
        self.models = {}
        self.mattes = {}

    def cascade(self, name):
        if name not in self.models:
            classifier = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / f"haarcascade_{CASCADES[name]}.xml"))
            if classifier.empty():
                raise ValueError(f"The offline {name.lower()} detector could not be opened.")
            self.models[name] = classifier
        return self.models[name]

    def cascades(self, gray, name, confidence):
        gray = cv2.equalizeHist(gray)
        neighbors = 2 + round(confidence/20)
        classifier = self.cascade(name)
        if name not in ("Eyes", "Smiles"):
            return classifier.detectMultiScale(gray, 1.12, neighbors, minSize=(22, 22))
        boxes = []
        for x, y, w, h in self.cascade("Faces").detectMultiScale(gray, 1.12, neighbors, minSize=(30, 30)):
            top, bottom = (y, y + h*2//3) if name == "Eyes" else (y+h//2, y+h)
            for a, b, c, d in classifier.detectMultiScale(
                    gray[top:bottom, x:x+w], 1.10, neighbors+2, minSize=(9, 7)):
                boxes.append((x+a, top+b, c, d))
        return boxes

    def model(self, key, factory, filename):
        if key not in self.models:
            path = ASSETS / filename
            if not path.is_file():
                raise ValueError(f"The offline {key.lower()} model is missing from this Nexus installation.")
            self.models[key] = factory(modelPath=str(path))
        return self.models[key]

    def boxes(self, image, gray, settings, limit, silhouette=False, stable=False):
        self.mattes.clear()
        name = settings.detector
        if name in CASCADE_DETECTORS:
            return self.cascades(gray, name, settings.confidence)
        confidence = max(.15, settings.confidence/100)
        if name == "Hands":
            palm = self.model("Hands", MPPalmDet, "palm_detection_mediapipe_2023feb.onnx")
            palm.score_threshold = confidence
            return [self.xywh(item[:4], .38) for item in palm.infer(image)[:limit]]
        person = self.model("People", PersonModel, "person_detection_mediapipe_2023mar.onnx")
        person.score_threshold = confidence
        people = person.infer(image)
        if name == "People":
            boxes = []
            for index, target in enumerate(people[:limit]):
                x, y = target[4:6]
                radius = float(np.linalg.norm(target[4:6] - target[6:8]))
                half_width = radius*(.88 if stable and silhouette else .58)
                fallback = (x-half_width,y-radius,2*half_width,2*radius)
                if silhouette and index < 3 and 8 < radius < max(gray.shape)*1.5:
                    if x+radius > 0 and x-radius < gray.shape[1] and y+radius > 0 and y-radius < gray.shape[0]:
                        pose = self.model("Body pose", MPPose, "pose_estimation_mediapipe_2023mar.onnx")
                        pose.conf_threshold = confidence
                        result = pose.infer(image, target.copy())
                        if result is not None and result[3].shape == gray.shape:
                            mask = result[3]
                            if stable:
                                bx,by = max(0,round(x-half_width)),max(0,round(y-radius))
                                right,bottom = min(gray.shape[1],round(x+half_width)),min(gray.shape[0],round(y+radius))
                                bw,bh = right-bx,bottom-by
                            else:
                                bx,by,bw,bh = cv2.boundingRect(mask)
                            crop = mask[by:by+bh,bx:bx+bw]
                            if min(bw,bh)>=5 and np.count_nonzero(crop)>25:
                                boxes.append((bx,by,bw,bh))
                                self.mattes[bx+bw/2,by+bh/2] = crop.copy()
                                continue
                if stable and silhouette:
                    left,top,w,h = fallback
                    bx,by = max(0,round(left)),max(0,round(top))
                    right,bottom = min(gray.shape[1],round(left+w)),min(gray.shape[0],round(top+h))
                    fallback = (bx,by,right-bx,bottom-by)
                boxes.append(fallback)
            return boxes

        pose = self.model("Feet", MPPose, "pose_estimation_mediapipe_2023mar.onnx")
        pose.conf_threshold = confidence
        boxes = []
        for target in people[:min(4, limit)]:
            center = target[4:6]
            reach = float(np.linalg.norm(center - target[6:8]))
            if not 8 < reach < max(gray.shape)*1.5:
                continue
            if (center[0]+reach <= 0 or center[0]-reach >= gray.shape[1]
                    or center[1]+reach <= 0 or center[1]-reach >= gray.shape[0]):
                continue
            result = pose.infer(image, target.copy())
            if result is None:
                continue
            landmarks = result[1]
            for first, second, third in ((27, 29, 31), (28, 30, 32)):
                foot = landmarks[[first, second, third]]
                visible = foot[np.min(foot[:, 3:5], axis=1) >= confidence, :2]
                if len(visible) >= 2:
                    left, top = visible.min(axis=0) - max(3, reach*.04)
                    right, bottom = visible.max(axis=0) + max(3, reach*.04)
                    boxes.append((left, top, right-left, bottom-top))
        return boxes

    @staticmethod
    def xywh(box, expand=0):
        left, top, right, bottom = box
        width, height = right-left, bottom-top
        return left-width*expand, top-height*expand, width*(1+2*expand), height*(1+2*expand)
