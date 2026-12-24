"""图片校正：去阴影、去红章颜色、转正、拉平。

思路：不去找纸的边（影子一挡就找错），而是看字。表格里同一行的字本该一样高、同一列的字本该对齐，
所以搜索一组歪斜和近大远小的参数，让字的高度和左右边缘最"聚拢"，再按这组参数把图拉平。
"""
import io

import cv2
import numpy as np
from PIL import Image, ImageOps

MAX_SIDE = 2400


def load(data):
    """上传的字节变成图片（按手机记下的方向转好），太大就缩小。"""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert('RGB')
    img = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
    s = MAX_SIDE / max(img.shape[:2])
    return cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else img


def even_light(gray):
    """除以估出来的纸面亮度，影子就没了。"""
    k = 4
    small = cv2.resize(gray, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA)
    paper = cv2.medianBlur(cv2.dilate(small, np.ones((9, 9), np.uint8)), 13)
    paper = cv2.resize(paper, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_LINEAR)
    return np.clip(gray.astype(np.float32) / np.maximum(paper, 24) * 250, 0, 255).astype(np.uint8)


def black_only(img):
    """每个点取三个颜色里最亮的一个：红章、蓝章会变浅，黑字还是黑的。"""
    return even_light(img.max(axis=2))


def color_ink(img):
    """彩色墨水（印章、蓝笔红笔）占的点，0/1 图。先按纸的颜色校白，免得把发黄的纸当成彩色。"""
    f = img.astype(np.float32)
    k = 4
    small = cv2.resize(f, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA)
    paper = cv2.dilate(small, np.ones((15, 15), np.uint8))
    paper = cv2.resize(cv2.GaussianBlur(paper, (0, 0), 6), (img.shape[1], img.shape[0]))
    f = np.clip(f / np.maximum(paper, 24) * 250, 0, 255)
    spread = f.max(axis=2) - f.min(axis=2)
    return ((spread > 60) & (f.min(axis=2) < 190)).astype(np.uint8)


def sharpness(gray):
    """清晰度：亮度变化的剧烈程度。越小越糊。"""
    return float(cv2.Laplacian(gray, cv2.CV_32F).var())


def _tight(v, sigma):
    d = v[:, None] - v[None, :]
    return float(np.exp(-(d / sigma) ** 2).sum())


def _search(f, a0, b0, da, db, rounds=4, n=9):
    """在 (a0±da, b0±db) 里找让 f 最大的一组，逐轮缩小范围。"""
    best = (f(a0, b0), a0, b0)
    for _ in range(rounds):
        _, ca, cb = best
        for a in np.linspace(ca - da, ca + da, n):
            for b in np.linspace(cb - db, cb + db, n):
                s = f(a, b)
                if s > best[0] + 1e-9:
                    best = (s, a, b)
        da, db = da / 3, db / 3
    return best[1], best[2]


def flatten_map(boxes, w, h):
    """从文字框推出"原图到拉平后"的 3x3 变换。boxes: n×4×2。"""
    boxes = np.asarray(boxes, float)
    if len(boxes) < 8:
        return np.eye(3), (w, h)
    top = boxes[:, 1] - boxes[:, 0]
    length = np.hypot(top[:, 0], top[:, 1])
    height = np.hypot(*(boxes[:, 3] - boxes[:, 0]).T)
    long = length > 3.5 * height
    if long.sum() < 4:
        long = length > 1.5 * height
    if long.sum() < 4:
        return np.eye(3), (w, h)
    angle = np.arctan2(top[long, 1], top[long, 0])
    order = np.argsort(angle)
    weight = np.cumsum(length[long][order])
    theta = float(angle[order][np.searchsorted(weight, weight[-1] / 2)])
    c, s = np.cos(-theta), np.sin(-theta)
    R = np.array([[c, -s], [s, c]])
    pts = boxes @ R.T
    mid = pts.mean(axis=1)
    xc, yc = np.median(mid[:, 0]), np.median(mid[:, 1])
    W, Hh = max(np.ptp(mid[:, 0]), 1), max(np.ptp(mid[:, 1]), 1)
    th = float(np.median(height))
    keep = height < 2.2 * th
    x, y = mid[keep, 0] - xc, mid[keep, 1] - yc
    left, right = pts[keep][:, [0, 3], 0].mean(1) - xc, pts[keep][:, [1, 2], 0].mean(1) - xc

    def rows(s0, s1):
        return _tight(y - (s0 + s1 * y / Hh) * x, .22 * th)

    s0, s1 = _search(rows, 0, 0, .03, .12)
    yy = y - (s0 + s1 * y / Hh) * x

    def columns(k0, k1):
        return sum(_tight(v - (k0 + k1 * v / W) * yy, .35 * th) for v in (left, right, x))

    k0, k1 = _search(columns, 0, 0, .08, .12)

    def back(xt, yt):
        """拉平后的点（相对中心）对应原图哪里。"""
        xo, yo = xt, yt
        for _ in range(30):
            xo = xt + (k0 + k1 * xo / W) * yt
            yo = yt + (s0 + s1 * yo / Hh) * xo
        return np.array([xo + xc, yo + yc]) @ R

    # 只留有字的那一块，四周留点边
    m = 2.2 * th
    xt = [float((v - (k0 + k1 * v / W) * yy).min()) if i == 0 else float((v - (k0 + k1 * v / W) * yy).max()) for i, v in enumerate((left, right))]
    x0, x1, y0, y1 = xt[0] - m, xt[1] + m, float(yy.min()) - m, float(yy.max()) + m
    size = (int(x1 - x0), int(y1 - y0))
    src = np.float32([back(x0, y0), back(x1, y0), back(x1, y1), back(x0, y1)])
    dst = np.float32([[0, 0], [size[0], 0], size, [0, size[1]]])
    return cv2.getPerspectiveTransform(src, dst), size


def move_points(pts, H):
    p = np.c_[np.asarray(pts, float).reshape(-1, 2), np.ones(len(np.asarray(pts).reshape(-1, 2)))] @ np.asarray(H).T
    return p[:, :2] / p[:, 2:]
