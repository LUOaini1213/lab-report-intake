"""调 RapidOCR（本地运行）。只借用它的"找字"和"认字"两个模型，方向判断自己做。

为什么不用它自带的逐行方向判断：它会把短数字当成倒着的字转 180 度，98 就成了 86。
这里改成整张图投票：挑最长的十来行判断方向，要转就整张一起转。
"""
import os
import pathlib
import threading
import time

import cv2
import numpy as np

from . import imaging

THREADS = int(os.environ.get('INTAKE_THREADS', '2'))
_lock = threading.Lock()
_engine = None


def _session(path, keep_memory):
    """自己开模型会话：不让空闲线程空转，认字模型复用内存。在忙的电脑上比默认设置省一多半时间。"""
    import onnxruntime as ort
    opt = ort.SessionOptions()
    opt.log_severity_level = 4
    opt.intra_op_num_threads = THREADS
    opt.inter_op_num_threads = 1
    opt.enable_cpu_mem_arena = keep_memory
    opt.add_session_config_entry('session.intra_op.allow_spinning', '0')
    return ort.InferenceSession(str(path), opt, providers=['CPUExecutionProvider'])


def engine():
    global _engine
    with _lock:
        if _engine is None:
            import rapidocr_onnxruntime
            models = pathlib.Path(rapidocr_onnxruntime.__file__).parent / 'models'
            e = rapidocr_onnxruntime.RapidOCR(intra_op_num_threads=THREADS, inter_op_num_threads=1)
            e.text_det.infer.session = _session(models / 'ch_PP-OCRv4_det_infer.onnx', False)
            e.text_rec.session.session = _session(models / 'ch_PP-OCRv4_rec_infer.onnx', True)
            e.text_rec.rec_image_shape = [3, 48, 64]  # 短的格子不必补成 320 宽
            _engine = e
        return _engine


def find_text(gray, max_side=None):
    """找出图上每段文字的四角。max_side：只要大概位置时，缩小了找，省时间。"""
    s = min(1.0, max_side / max(gray.shape)) if max_side else 1.0
    small = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray
    boxes, _ = engine().text_det(cv2.cvtColor(small, cv2.COLOR_GRAY2BGR))
    return np.asarray(boxes if boxes is not None and len(boxes) else np.zeros((0, 4, 2)), np.float32) / s


def crop(gray, box, pad=0.0, scale=1.0):
    """把一个四边形剪成横平竖直的小图。pad 是四周多留几成字高。"""
    box = np.asarray(box, np.float32)
    w, h = np.hypot(*(box[1] - box[0])), np.hypot(*(box[3] - box[0]))
    ux, uy = (box[1] - box[0]) / max(w, 1), (box[3] - box[0]) / max(h, 1)
    p = pad * h
    src = np.float32([box[0] - ux * p - uy * p, box[1] + ux * p - uy * p, box[2] + ux * p + uy * p, box[3] - ux * p + uy * p])
    W, Hh = max(4, int((w + 2 * p) * scale)), max(4, int((h + 2 * p) * scale))
    M = cv2.getPerspectiveTransform(src, np.float32([[0, 0], [W, 0], [W, Hh], [0, Hh]]))
    return cv2.warpPerspective(gray, M, (W, Hh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def read_crops(crops):
    """认一批小图，返回 [(文字, 把握)]。"""
    if not crops:
        return []
    res, _ = engine().text_rec([cv2.cvtColor(c, cv2.COLOR_GRAY2BGR) if c.ndim == 2 else c for c in crops])
    return [(r[0], float(r[1])) for r in res]


def _upright(gray, boxes):
    """整张图该转多少度：0、90、180、270。"""
    turn = 0
    w = np.hypot(*(boxes[:, 1] - boxes[:, 0]).T)
    h = np.hypot(*(boxes[:, 3] - boxes[:, 0]).T)
    if (h[h > 2 * w] ** 2).sum() > (w[w > 2 * h] ** 2).sum():
        turn = 90
        gray = cv2.rotate(gray, cv2.ROTATE_90_CLOCKWISE)
        boxes = find_text(gray, 1280)
        w = np.hypot(*(boxes[:, 1] - boxes[:, 0]).T)
        h = np.hypot(*(boxes[:, 3] - boxes[:, 0]).T)
    pick = np.argsort(-w / np.maximum(h, 1))[:12]
    if len(pick) >= 3:
        crops = [cv2.cvtColor(crop(gray, boxes[i]), cv2.COLOR_GRAY2BGR) for i in pick]
        _, votes, _ = engine().text_cls(crops)
        if sum(label == '180' for label, _ in votes) > len(votes) / 2:
            turn += 180
    return turn


ROTATE = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def read_page(img):
    """整页：转正、拉平、找字、认字。

    返回 dict：
      tokens  每段文字 {text, score, box(拉平图上的四角)}
      H       原图到拉平图的 3x3 变换
      flat    拉平后的彩图；gray 是去掉影子和彩色墨水的灰图
    """
    t0 = time.perf_counter()
    gray = imaging.black_only(img)
    boxes = find_text(gray, 1280)
    H = np.eye(3)
    size = (img.shape[1], img.shape[0])
    if len(boxes) >= 8:
        turn = _upright(gray, boxes)
        if turn:
            h, w = img.shape[:2]
            img, gray = cv2.rotate(img, ROTATE[turn]), cv2.rotate(gray, ROTATE[turn])
            H = {90: np.array([[0, -1, h], [1, 0, 0], [0, 0, 1.]]), 180: np.array([[-1, 0, w], [0, -1, h], [0, 0, 1.]]),
                 270: np.array([[0, 1, 0], [-1, 0, w], [0, 0, 1.]])}[turn]
            boxes = find_text(gray, 1280)
        F, size = imaging.flatten_map(boxes, img.shape[1], img.shape[0])
        # 字太小就放大一点再认；整张图别超过 2000 点
        th = float(np.median(np.hypot(*(boxes[:, 3] - boxes[:, 0]).T)))
        s = float(np.clip(34 / max(th, 1), .8, 1.8))
        s = min(s, 2000 / max(size))
        F = np.diag([s, s, 1.0]) @ F
        size = (max(32, int(size[0] * s)), max(32, int(size[1] * s)))
        img = cv2.warpPerspective(img, F, size, flags=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
        gray = imaging.black_only(img)
        H = F @ H
        boxes = find_text(gray)
    crops = [crop(gray, b) for b in boxes]
    tokens = [{'text': t, 'score': round(s, 4), 'box': [[round(float(x), 1), round(float(y), 1)] for x, y in b]}
              for b, (t, s) in zip(boxes, read_crops(crops)) if t.strip()]
    return {'tokens': tokens, 'H': H, 'flat': img, 'gray': gray, 'size': list(size),
            'sharpness': round(imaging.sharpness(gray), 1), 'seconds': round(time.perf_counter() - t0, 3)}
