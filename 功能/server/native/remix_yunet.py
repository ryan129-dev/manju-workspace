"""Offline fallback when Vision cannot allocate image buffers."""
import json
import sys

import cv2


def inspect(engine, path):
    image = cv2.imread(path)
    height, width = image.shape[:2]
    engine.setInputSize((width, height))
    _, found = engine.detect(image)
    boxes = [] if found is None else found.tolist()
    return dict(faces=len(boxes), faceHeight=max((h / height for x, y, w, h, *_ in boxes), default=0),
                centers=sorted((x + w / 2) / width for x, y, w, h, *_ in boxes))


if __name__ == '__main__':
    cv2.setNumThreads(2)
    engine = cv2.FaceDetectorYN_create(sys.argv[1], '', (320, 320), 0.75, 0.3)
    print(json.dumps([inspect(engine, arg) for arg in sys.argv[2:]]))
