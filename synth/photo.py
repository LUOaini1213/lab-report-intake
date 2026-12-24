"""把画好的单子变成"手机拍的"或"扫描的"：盖章、手写改数、歪斜、阴影、模糊。

每一步都记下几何变换，这样标准答案里的位置也能跟着搬到最后那张图上。
"""
import cv2
import numpy as np
from PIL import Image, ImageDraw

from .render import font

CONDITIONS = ['清楚', '歪斜', '模糊', '阴影', '盖章遮挡', '手写改数']


def add_stamp(im, marks, rng):
    """红色（少数蓝色）圆章，压在表格右半边的结果、参考范围上。返回图和被压住的格子。"""
    w, h = im.size
    cells = [m for m in marks if m.get('field') in ('result', 'ref', 'unit')]
    c = cells[int(rng.integers(len(cells)))]['box']
    r = int(rng.integers(85, 125) * min(1.0, w / 1000 + .15))
    cx = int(np.clip((c[0] + c[2]) / 2 + rng.integers(-40, 40), r, w - r))
    cy = int(np.clip((c[1] + c[3]) / 2 + rng.integers(-40, 40), r, h - r))
    color = (200, 30, 35) if rng.random() < .8 else (45, 55, 170)
    layer = Image.new('L', (2 * r + 20, 2 * r + 20), 0)
    d = ImageDraw.Draw(layer)
    o = r + 10
    d.ellipse((10, 10, 2 * r + 10, 2 * r + 10), outline=255, width=max(4, r // 18))
    pts = [(o + r * .42 * (1 if k % 2 == 0 else .4) * np.sin(k * np.pi / 5), o - r * .42 * (1 if k % 2 == 0 else .4) * np.cos(k * np.pi / 5)) for k in range(10)]
    d.polygon(pts, fill=255)
    words = '虚构样张检验专用章'
    for i, ch in enumerate(words):
        a = np.pi * (1.15 - 1.3 * i / (len(words) - 1))
        g = Image.new('L', (60, 60), 0)
        ImageDraw.Draw(g).text((30, 30), ch, font=font('song', max(16, r // 4)), fill=255, anchor='mm')
        g = g.rotate(np.degrees(a) - 90)
        layer.paste(255, (int(o + r * .76 * np.cos(a) - 30), int(o - r * .76 * np.sin(a) - 30)), g)
    layer = layer.rotate(float(rng.uniform(-25, 25)))
    # 印泥不匀：有的地方淡、有的地方断开
    speck = cv2.GaussianBlur(rng.random((layer.size[1], layer.size[0])).astype(np.float32), (0, 0), 2.2)
    speck = np.clip((speck - speck.min()) / (np.ptp(speck) + 1e-6) * 1.6, 0, 1)
    alpha = np.asarray(layer).astype(np.float32) / 255 * speck * float(rng.uniform(.6, .95))
    a = np.asarray(im).astype(np.float32).copy()
    y0, x0 = cy - o, cx - o
    ys, xs = slice(max(0, y0), min(h, y0 + alpha.shape[0])), slice(max(0, x0), min(w, x0 + alpha.shape[1]))
    al = alpha[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0, None]
    a[ys, xs] *= (1 - al) + al * np.array(color, np.float32) / 255
    ink = np.zeros((h, w), np.float32)
    ink[ys, xs] = al[..., 0]
    hit = []
    for m in marks:
        b = m['box']
        if 'row' in m and ink[max(0, b[1]):b[3], max(0, b[0]):b[2]].size and (ink[b[1]:b[3], b[0]:b[2]] > .3).mean() > .08:
            hit.append([m['row'], m['field']])
    return Image.fromarray(a.clip(0, 255).astype(np.uint8)), hit


def new_number(value, rng):
    """手写的新数：改掉一位或两位数字，位数不变，大小还在说得过去的范围里（0.6 到 1.6 倍），不靠"离谱"露馅。"""
    digits = [i for i, c in enumerate(value) if c.isdigit()]
    for _ in range(200):
        out = list(value)
        for i in rng.choice(digits, size=min(len(digits), int(rng.integers(1, 3))), replace=False):
            out[i] = str(int(rng.integers(0, 10)))
        new = ''.join(out)
        if new != value and .6 * float(value) <= float(new) <= 1.6 * float(value) and not (new[0] == '0' and value[0] != '0'):
            return new
    return value[:-1] + str((int(value[-1]) + 1) % 10)


def add_handwriting(im, marks, rows, rng, fonts):
    """一到两个结果被人用笔改过。返回图和 {行号: 新数}。印的旧数还在，正确答案换成手写的新数。"""
    im = im.copy()
    d = ImageDraw.Draw(im)
    changed = {}
    cells = [m for m in marks if m.get('field') == 'result' and not rows[m['row']]['op']]
    for m in rng.choice(np.array(cells, dtype=object), size=int(rng.integers(1, 3)), replace=False):
        x0, y0, x1, y1 = m['box']
        old = rows[m['row']]['value']
        ink = [(25, 45, 150), (30, 30, 35), (190, 30, 40)][int(rng.choice(3, p=[.45, .4, .15]))]
        h = y1 - y0
        style = rng.choice(['beside', 'above', 'overwrite'], p=[.5, .25, .25])
        if style == 'overwrite':  # 直接在原来的一位数字上描改
            while True:
                i = int(rng.choice([i for i, c in enumerate(old) if c.isdigit()]))
                c = str((int(old[i]) + int(rng.integers(1, 10))) % 10)
                new = old[:i] + c + old[i + 1:]
                if len(old) == 1 or .5 * float(old) <= float(new) <= 2 * float(old):
                    break
            cw = (x1 - x0) / len(old)
            f = font(fonts[int(rng.integers(len(fonts)))], int(h * 1.5))
            for dx in (0, 1):
                d.text((x0 + cw * (i + .5) + dx, (y0 + y1) / 2), c, font=f, fill=ink, anchor='mm')
        else:
            new = new_number(old, rng)
            for k in range(int(rng.integers(1, 3))):
                ya, yb = (y0 + y1) / 2 + rng.uniform(-3, 3) + k * 4, (y0 + y1) / 2 + rng.uniform(-3, 3) + k * 4
                d.line((x0 - 4, ya, x1 + 4, yb), fill=ink, width=int(rng.integers(2, 4)))
            f = font(fonts[int(rng.integers(len(fonts)))], int(h * 1.35))
            at = (x1 + 8, (y0 + y1) / 2 - rng.uniform(0, 5)) if style == 'beside' else (x0 + rng.uniform(0, 10), y0 - h * .35)
            d.text(at, new, font=f, fill=ink, anchor='lm')
        changed[m['row']] = {'printed': old, 'written': new, 'style': str(style), 'ink': '蓝' if ink[2] > 100 else '红' if ink[0] > 100 else '黑'}
    return im, changed


def background(w, h, rng):
    """桌面：深色，带一点木纹。"""
    base = np.array([[70, 95, 125], [95, 85, 80], [60, 60, 65], [110, 90, 70]][int(rng.integers(4))], np.float32)
    grain = cv2.resize(rng.normal(0, 1, (h // 6 + 1, 8)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    return np.clip(base + grain[..., None] * 9 + rng.normal(0, 3, (h, w, 1)), 0, 255).astype(np.float32)


def shoot(im, condition, rng, blur=None):
    """返回 (最终图 BGR, 3x3 变换, 参数说明)。blur 指定只用哪一种模糊，不指定就随机。"""
    page = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR).astype(np.float32)
    h, w = page.shape[:2]
    u = rng.uniform
    note = {}
    scan = condition in ('清楚', '盖章遮挡', '手写改数', '模糊') and rng.random() < .45
    tilt = u(4, 12) * rng.choice([-1, 1]) if condition == '歪斜' else u(-.4, .4) if scan else u(-1.8, 1.8)
    warp = 0.0 if scan else u(.03, .07) if condition == '歪斜' else u(0, .015)
    pad = .02 if scan else .07
    rot = abs(np.radians(tilt))
    cw, ch = int(w * np.cos(rot) + h * np.sin(rot) + 2 * pad * w), int(h * np.cos(rot) + w * np.sin(rot) + 2 * pad * h)
    corners = np.array([[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]])
    c, s = np.cos(np.radians(tilt)), np.sin(np.radians(tilt))
    dst = corners @ np.array([[c, s], [-s, c]]) + [cw / 2, ch / 2]
    dst += rng.uniform(-1, 1, (4, 2)) * warp * min(w, h)
    dst = np.clip(dst, 2, [cw - 3, ch - 3])
    H = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), np.float32(dst))
    page *= u(.93, 1.0) * np.array([u(.93, 1.0), u(.97, 1.0), 1.0], np.float32)  # 纸的颜色
    bg = np.full((ch, cw, 3), u(225, 250), np.float32) if scan else background(cw, ch, rng)
    mask = cv2.warpPerspective(np.ones((h, w), np.float32), H, (cw, ch), flags=cv2.INTER_LINEAR)[..., None]
    img = cv2.warpPerspective(page, H, (cw, ch), flags=cv2.INTER_LINEAR) * mask + bg * (1 - mask)
    note.update(scan=bool(scan), tilt=round(float(tilt), 2), warp=round(float(warp), 3))

    if not scan:  # 光线一头亮一头暗
        gx, gy = np.meshgrid(np.linspace(-1, 1, cw), np.linspace(-1, 1, ch))
        a = u(0, 6.28)
        img *= (1 - u(.02, .12) * (1 + gx * np.cos(a) + gy * np.sin(a)) / 2)[..., None]
    if condition == '阴影':
        shade = np.ones((ch, cw), np.float32)
        for _ in range(int(rng.integers(1, 3))):  # 手或手机挡出来的影子
            cx, cy, r = u(.1, .9) * cw, u(.1, .9) * ch, u(.25, .55) * max(cw, ch)
            ang = np.sort(rng.uniform(0, 6.28, 7))
            poly = np.stack([cx + r * np.cos(ang) * rng.uniform(.6, 1, 7), cy + r * np.sin(ang) * rng.uniform(.6, 1, 7)], 1)
            m = np.zeros((ch, cw), np.float32)
            cv2.fillPoly(m, [poly.astype(np.int32)], 1.0)
            dark = u(.35, .7)
            shade *= 1 - cv2.GaussianBlur(m, (0, 0), float(u(12, 55))) * (1 - dark)
        img *= shade[..., None]
        note['darkest'] = round(float(shade.min()), 2)
    if condition == '模糊':
        kind = rng.choice(['focus', 'motion', 'lowres'])
        kind = blur or kind
        if kind == 'focus':
            sig = u(1.1, 2.0)
            img = cv2.GaussianBlur(img, (0, 0), float(sig))
            note['focus_blur'] = round(float(sig), 2)
        elif kind == 'motion':
            k = int(rng.integers(5, 10))
            ker = np.zeros((k, k), np.float32)
            a = u(0, 3.14)
            cv2.line(ker, (int(k / 2 - k * np.cos(a)), int(k / 2 - k * np.sin(a))), (int(k / 2 + k * np.cos(a)), int(k / 2 + k * np.sin(a))), 1.0)
            img = cv2.filter2D(img, -1, ker / ker.sum())
            note['motion_blur'] = k
        else:  # 微信里转过几手的小图
            f = u(.5, .68)
            img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            H = np.diag([f, f, 1.0]) @ H
            note['shrunk_to'] = round(float(f), 2)
    img += rng.normal(0, u(1.5, 4.5), img.shape)
    q = int(rng.integers(55, 72)) if condition == '模糊' else int(rng.integers(72, 90))
    note['jpeg_quality'] = q
    return img.clip(0, 255).astype(np.uint8), H, note


def move(box, H):
    """页面上的方框搬到最后那张图上，变成四边形。"""
    x0, y0, x1, y1 = box
    pts = np.array([[x0, y0, 1], [x1, y0, 1], [x1, y1, 1], [x0, y1, 1]], float) @ H.T
    return [[round(float(a / c), 1), round(float(b / c), 1)] for a, b, c in pts]
