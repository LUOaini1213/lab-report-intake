"""一张图能看到的全部"证据"：每段文字、第二遍第三遍怎么读、有没有彩色墨水、有没有划掉的线。

要看像素的事都在这里做完，存成 JSON；后面分列、检查全是纯文字逻辑，不用再碰图。
"""
import re
import time

import cv2
import numpy as np

from . import imaging, ocr
from .parse import clean

def worth_second_look(text):
    """数、单位、范围、日期要读第二遍；项目名（NEUT%）和一长串号码（证件号、电话）不用。"""
    if re.fullmatch(r'[A-Za-z\-/()（）]*[A-Za-z][%#)）]*', text) and not re.search(r'/[Ll1I|]$', text) or re.search(r'\d{9,}', text):
        return False
    return bool(re.search(r'\d|/|%|[<>≤≥]', text)) and not re.fullmatch(r'[一-鿿（(A-Za-z\-]+%[)）]?', text)




def _dark(gray):
    """字迹为 1 的二值图。"""
    t, m = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    return m if t < 235 else np.zeros_like(gray)


def _parts(mask):
    """连在一起的墨迹块：x0, y0, x1, y1, 面积。去掉太小的噪点。"""
    n, _, stat, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    return [(x, y, x + w, y + h, a) for x, y, w, h, a in stat[1:n] if a >= 6]


def strike(gray_crop):
    """有没有一条横线穿过字的中间。返回横线长度占这格宽度的比例。"""
    h, w = gray_crop.shape
    m = _dark(gray_crop)
    k = max(8, int(h * 1.1))
    if w < k:
        return 0.0
    line = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((1, k), np.uint8))
    best = 0
    for x0, y0, x1, y1, _ in _parts(line):
        mid = (y0 + y1) / 2 / h
        if .22 < mid < .78 and (y1 - y0) < .45 * h:
            best = max(best, x1 - x0)
    return round(best / w, 3)


def uneven(gray_crop):
    """最高的一个字比中间那个字高多少倍。印出来的数字一样高；描改过的那一位往往高出一截。"""
    h, w = gray_crop.shape
    hs = sorted(y1 - y0 for x0, y0, x1, y1, a in _parts(_dark(gray_crop)) if y1 - y0 > .3 * h and x1 - x0 < 1.6 * h)
    return round(hs[-1] / hs[len(hs) // 2], 3) if len(hs) >= 3 else 1.0


def thick(gray_crop, skip=''):
    """笔画最粗的一个字，是中间那个字的几倍。印的数字一样粗；用笔描改过的那一位，新旧两层笔画叠着，会粗一截。

    这一条专门抓"用黑笔在原数字上描改"：颜色一样、没有划线，识别往往还能认成一个好好的数。
    skip：数字前后有箭头时，那一头的第一块不算。
    """
    big = cv2.resize(gray_crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    m = _dark(big)
    far = cv2.distanceTransform(m, cv2.DIST_L2, 3)
    n, label, stat, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    tall = sorted((i for i in range(1, n) if stat[i][3] > .3 * m.shape[0] and stat[i][4] > 30), key=lambda i: stat[i][0])
    tall = tall[1:] if skip == 'first' else tall[:-1] if skip == 'last' else tall
    if len(tall) < 2:
        return 1.0
    w = [float(np.percentile(far[label == i], 95)) for i in tall]
    return round(max(w) / float(np.median(w)), 3)


def edge_gaps(gray_crop):
    """第一笔后面、最后一笔前面，各空开多远（除以字高）。

    紧挨着数字的小箭头，照片一糊就会被认成 1："21.3↓"读成"21.31"，"↑51.6"读成"151.6"，而且读三遍都一样。
    真的 1 和旁边的数字挨得近（不到 0.28），箭头和数字之间有个空（0.35 以上），量一下就分得出来。
    """
    big = cv2.resize(gray_crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    m = _dark(big)
    lines = np.where(m.any(axis=1))[0]
    if not len(lines):
        return [0.0, 0.0]
    high = lines[-1] - lines[0] + 1
    inked = np.r_[False, m.sum(axis=0) >= max(1, .04 * high), False]
    edges = np.flatnonzero(np.diff(inked.astype(np.int8)))
    runs = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a >= 2]
    if len(runs) < 2:
        return [0.0, 0.0]
    return [round(float((runs[1][0] - runs[0][1]) / high), 3), round(float((runs[-1][0] - runs[-2][1]) / high), 3)]


def small_power(gray_crop):
    """×10⁹/L 右上角的小数字：单独剪出来放大再认。返回放大后的小图或 None。"""
    big = cv2.resize(gray_crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    parts = [p for p in _parts(_dark(big)) if p[4] >= 30]
    if len(parts) < 4:
        return None
    top, bottom = min(p[1] for p in parts), max(p[3] for p in parts)
    H = bottom - top
    left, right = min(p[0] for p in parts), max(p[2] for p in parts)
    raised = [p for p in parts if p[3] < top + .68 * H and .22 * H < p[3] - p[1] < .75 * H and left + .3 * (right - left) < p[0] < left + .85 * (right - left)]
    if not raised:
        return None
    x0, y0, x1, y1 = min(p[0] for p in raised), min(p[1] for p in raised), max(p[2] for p in raised), max(p[3] for p in raised)
    pad = int(.25 * (y1 - y0)) + 2
    piece = big[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad]
    s = 48 / piece.shape[0]
    return cv2.copyMakeBorder(cv2.resize(piece, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC), 4, 4, 14, 14, cv2.BORDER_REPLICATE)


def gather(img):
    """一张 BGR 图的全部证据。"""
    t0, c0 = time.perf_counter(), time.process_time()
    page = ocr.read_page(img)
    flat, gray = page.pop('flat'), page.pop('gray')
    plain = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    ink = imaging.color_ink(flat)
    jobs, crops = [], []
    for i, t in enumerate(page['tokens']):
        box = np.float32(t['box'])
        x0, y0 = np.floor(box.min(0)).astype(int)
        x1, y1 = np.ceil(box.max(0)).astype(int)
        h = max(6, y1 - y0)
        around = ink[max(0, y0 - h // 3):y1 + h // 4, max(0, x0 - h // 4):x1 + h // 4]
        t['color'] = round(float(around.mean()), 4) if around.size else 0.0
        if not worth_second_look(clean(t['text'])):
            continue
        own = ocr.crop(gray, box, pad=.06)
        t['strike'], t['uneven'] = strike(own), uneven(own)
        s = clean(t['text'])
        if re.fullmatch(r'[↑↓←→]?\d+(\.\d+)?[↑↓←→HL]?', s):
            t['thick'] = thick(own, 'first' if not s[0].isdigit() else 'last' if not s[-1].isdigit() else '')
        if re.search(r'^[1lI|]\d|\d[1lI|]$', clean(t['text'])):
            t['gaps'] = edge_gaps(own)
        # 第二遍：看没去影子、没去颜色的原样，四周多留一点；第三遍：横向拉宽四分之一再读
        second = ocr.crop(plain, box, pad=.12)
        third = cv2.resize(own, None, fx=1.25, fy=1, interpolation=cv2.INTER_CUBIC)
        jobs += [(i, 'again'), (i, 'again')]
        crops += [second, third]
        if '/' in t['text'] and re.search(r'10|1[0Oo]', t['text']):
            p = small_power(ocr.crop(gray, box, pad=.05))
            if p is not None:
                jobs.append((i, 'power'))
                crops.append(p)
    for (i, key), (text, score) in zip(jobs, ocr.read_crops(crops)):
        page['tokens'][i].setdefault(key, []).append([text, round(score, 4)])
    page['H'] = [[float(f'{v:.8g}') for v in row] for row in np.asarray(page['H'])]
    page['stamp'] = round(float(ink.mean()), 5)
    page['seconds'] = round(time.perf_counter() - t0, 2)
    page['cpu_seconds'] = round(time.process_time() - c0, 2)
    return page
