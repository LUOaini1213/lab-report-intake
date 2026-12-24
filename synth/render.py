"""按版式说明把一张单子画成图，同时记下每个字段画在哪里（当标准答案用）。"""
import pathlib
from decimal import Decimal

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = pathlib.Path('C:/Windows/Fonts')
FONTS = {'song': ('simsun.ttc', 0), 'nsong': ('simsun.ttc', 1), 'hei': ('simhei.ttf', 0), 'yahei': ('msyh.ttc', 0),
         'deng': ('Deng.ttf', 0), 'fang': ('simfang.ttf', 0), 'kai': ('simkai.ttf', 0), 'notosans': ('NotoSansSC-VF.ttf', 0),
         'notoserif': ('NotoSerifSC-VF.ttf', 0),
         # 手写：前两种给调试卷，后几种只给考试卷
         'hand1': ('Inkfree.ttf', 0), 'hand2': ('segoeprb.ttf', 0), 'hand3': ('MISTRAL.TTF', 0), 'hand4': ('STXINGKA.TTF', 0), 'hand5': ('LHANDW.TTF', 0)}
SUP = {'10^9/L': ('×10', '9', '/L'), '10^12/L': ('×10', '12', '/L')}
_cache = {}


def font(name, size):
    key = (name, size)
    if key not in _cache:
        file, index = FONTS[name]
        path = FONT_DIR / file
        if not path.exists():
            raise SystemExit(f'本机没有字体 {path}。合成单子只能在装了这些字体的 Windows 上重画；仓里已经带了画好的图。')
        _cache[key] = ImageFont.truetype(str(path), size, index=index)
    return _cache[key]


def unit_text(unit, style):
    if unit in SUP:
        n = SUP[unit][1]
        return {'caret': f'10^{n}/L', 'star': f'10*{n}/L', 'x_caret': f'×10^{n}/L', 'sup': None}[style]
    return unit


def printed_ref(row, spec):
    """单子上印出来的参考范围：文字、下限、上限。只有上限的项目，有的版式印成 0-5.2，有的印成 <5.2。"""
    lo, hi = row['low'], row['high']
    if lo is None:
        text = spec['upper_only'].format(hi=hi)
        return text, '0' if text.lstrip('(').startswith('0') else None, hi
    if hi is None:
        return spec['lower_only'].format(lo=lo), lo, None
    return spec['ref_style'].format(lo=lo, hi=hi), lo, hi


def high_low(row):
    v = Decimal(row['value'])
    if row['low'] is not None and v < Decimal(row['low']):
        return 'L'
    if row['high'] is not None and v > Decimal(row['high']):
        return 'H'
    return ''


class Page:
    def __init__(self, w, h):
        self.im = Image.new('RGB', (w, h), 'white')
        self.d = ImageDraw.Draw(self.im)
        self.marks = []

    def text(self, x, y, s, name, size, anchor='lm', fill=(25, 25, 28), max_w=None, **mark):
        """画一段字，返回右边界。max_w：太长就缩小字号，和真单子的做法一样。"""
        f = font(name, size)
        while max_w and self.d.textlength(s, font=f) > max_w and size > 13:
            size -= 1
            f = font(name, size)
        box = self.d.textbbox((x, y), s, font=f, anchor=anchor)
        self.d.text((x, y), s, font=f, anchor=anchor, fill=fill)
        if mark:
            self.marks.append({**mark, 'text': s, 'box': [int(b) for b in box]})
        return box[2]

    def power(self, x, y, unit, name, size, **mark):
        """带小指数的单位：×10⁹/L。"""
        a, n, b = SUP[unit]
        x0 = x
        x = self.text(x, y, a, name, size)
        x = self.text(x + 1, y - int(size * .38), n, name, max(10, int(size * .62)))
        x = self.text(x + 1, y, b, name, size)
        self.marks.append({**mark, 'text': a + n + b, 'box': [int(x0), int(y - size * .75), int(x), int(y + size * .55)]})

    def line(self, x0, y0, x1, y1, w=2, dash=False, name=None, size=None):
        if dash:
            n = int((x1 - x0) / self.d.textlength('-', font=font(name, size)))
            self.text(x0, y0, '-' * n, name, size)
        else:
            self.d.line((x0, y0, x1, y1), fill=(40, 40, 45), width=w)


def render(spec, sheet, rng):
    """sheet: hospital/patient/dates/rows/kind_text。返回 PIL 图和标记列表。"""
    rows = sheet['rows']
    w, h = spec['page']
    m, size, rh, body = spec['margin'], spec['size'], spec['row_h'], spec['body_font']
    lines_per_item = 2 if spec.get('two_line') else 1
    if not h:  # 小票：有多少项就多长
        h = 520 + len(rows) * rh * lines_per_item + 190
    p = Page(w, h)
    words = {k: v for k, v in sheet['patient'].items()}
    y = m + 10

    # 抬头
    fmt = {'hospital': spec['hospital'], 'kind': sheet['kind_text']}
    p.text(w / 2, y + 12, spec['title'].format(**fmt), spec['title_font'], int(size * 1.5), 'mm', max_w=w - 2 * m, field='title')
    y += int(size * 2.4)
    if spec.get('subtitle'):
        p.text(w / 2, y, spec['subtitle'].format(**fmt), spec['title_font'], int(size * 1.15), 'mm')
        y += int(size * 1.9)
    if spec.get('name_again') == 'barcode':  # 条码下面又印一遍姓名，没有"姓名"两个字当提示
        bx = w - m - 250
        for k in range(60):
            if rng.random() < .55:
                p.d.rectangle((bx + k * 4, m - 30, bx + k * 4 + int(rng.integers(1, 4)), m + 2), fill='black')
        end = p.text(bx, m + 16, words['name'], body, size - 5, field='pii', type='name')
        p.text(end + 12, m + 16, f"{words['sex']} {words['age']}", body, size - 5)

    def info_line(items, y):
        span = (w - 2 * m) / len(items)
        for i, (key, label) in enumerate(items):
            x = p.text(m + i * span, y, label, body, size)
            value = words.get(key, '')
            mark = {}
            if key in ('name', 'id', 'phone'):
                mark = {'field': 'pii', 'type': key}
            elif key in ('sex', 'age'):
                mark = {'field': key}
            elif key in ('sampled', 'reported'):
                mark = {'field': key}
                value = sheet[key].strftime(spec['date_fmt'])
            if value:
                p.text(x + 4, y, value, body, size, max_w=m + (i + 1) * span - x - 10, **mark)

    for items in spec['info']:
        info_line(items, y)
        y += int(size * 1.7)
    if spec['dates_at'] == 'top':
        if w < 800:
            for d in spec['dates']:
                info_line([d], y)
                y += int(size * 1.6)
        else:
            info_line(spec['dates'], y)
            y += int(size * 1.7)

    # 表格
    dashed = spec['lines'] == 'dash'
    y += 6
    top = y
    n_blocks = spec['blocks']
    gap = 36 if n_blocks > 1 else 0
    bw = (w - 2 * m - gap * (n_blocks - 1)) / n_blocks
    per_block = -(-len(rows) // n_blocks)
    if spec['lines'] != 'none':
        p.line(m, y, w - m, y, dash=dashed, name=body, size=size)

    def cols(x0):
        out, x = [], x0
        for key, head, frac in spec['columns']:
            out.append((key, head, x, frac * bw))
            x += frac * bw
        return out

    head_y = y + rh // 2 + 4
    if spec.get('two_line'):
        p.text(m, head_y, spec['name_header'], body, size)
        head_y += rh
    for b in range(n_blocks):
        for key, head, x, cw in cols(m + b * (bw + gap)):
            centered = spec['lines'] == 'grid' or key in ('seq', 'flag') or (key == 'result' and spec['result_align'] == 'center')
            p.text(x + cw / 2 if centered else x + 6, head_y, head, body, size, 'mm' if centered else 'lm', max_w=cw - 4)
    y = head_y + rh // 2 + 2
    if spec['lines'] != 'none':
        p.line(m, y, w - m, y, dash=dashed, name=body, size=size)
    body_top = y + 2
    below = size * (1.4 + 1.7 * ((spec['dates_at'] == 'bottom') + 1)) + 34   # 页脚要占的高度
    if w >= 800:
        rh = min(rh, (h - 30 - body_top - below) / (per_block * lines_per_item))

    for i, row in enumerate(rows):
        b, k = divmod(i, per_block)
        cy = body_top + k * rh * lines_per_item + rh / 2 + 2
        zh = spec['words'].get(row['code'], sheet['zh'][row['code']])
        name = spec['name_style'].format(zh=zh, abbr=sheet['abbr'][row['code']])
        mark = high_low(row)
        value = row['op'] + row['value']
        x0 = m + b * (bw + gap)
        if spec.get('two_line'):
            p.text(m, cy, name, body, size, max_w=w - 2 * m, field='item', row=i)
            cy += rh
        for key, _, x, cw in cols(x0):
            centered = spec['lines'] == 'grid' and key != 'name'
            ax, anchor = (x + cw / 2, 'mm') if centered else (x + 6, 'lm')
            if key == 'seq':
                p.text(x + cw / 2, cy, str(i + 1), body, size, 'mm')
            elif key == 'name':
                p.text(x + 6, cy, name, body, size, 'lm', max_w=cw - 10, field='item', row=i)
            elif key == 'abbr':
                p.text(ax, cy, sheet['abbr'][row['code']], body, size, anchor, max_w=cw - 6, field='abbr', row=i)
            elif key == 'result':
                arrow = {'H': '↑', 'L': '↓', '': ''}[mark]
                word = {'arrow_after': f' {arrow}', 'HL_after': f' {mark}'}.get(spec['flag'], '') if mark else ''
                if spec['flag'] == 'star_before' and mark:
                    ax = p.text(ax, cy, '*', body, size)
                if spec['flag'] == 'arrow_before' and mark:
                    ax = p.text(ax, cy, arrow, body, size, field='flag', row=i) + 1
                end = p.text(ax, cy, value, body, size, anchor, field='result', row=i)
                if word:
                    p.text(end, cy, word, body, size, 'lm', field='flag', row=i)
            elif key == 'flag' and mark:
                shown = {'arrow': {'H': '↑', 'L': '↓'}, 'HL': {'H': 'H', 'L': 'L'}, 'word': {'H': '偏高', 'L': '偏低'},
                         'gaodi': {'H': '高', 'L': '低'}}[spec['flag']][mark]
                p.text(x + cw / 2, cy, shown, body, size, 'mm', field='flag', row=i)
            elif key == 'unit' and row['unit']:
                shown = unit_text(row['unit'], spec['unit_style'])
                if shown is None:
                    p.power(x + 6, cy, row['unit'], body, size, field='unit', row=i)
                else:
                    p.text(ax, cy, shown, body, size, anchor, max_w=cw - 6, field='unit', row=i)
            elif key == 'ref':
                p.text(ax, cy, printed_ref(row, spec)[0], body, size, anchor, max_w=cw - 6, field='ref', row=i)
        if spec['lines'] == 'grid':
            p.line(m, cy + rh / 2, w - m, cy + rh / 2, 1)
    y = body_top + per_block * rh * lines_per_item + 4
    if spec['lines'] == 'grid':
        for x in [c[2] for c in cols(m)] + [w - m]:
            p.line(x, top, x, y - 2, 1)
    elif spec['lines'] != 'none':
        p.line(m, y, w - m, y, dash=dashed, name=body, size=size)
    if n_blocks > 1:
        for b in range(1, n_blocks):
            x = m + b * (bw + gap) - gap / 2
            p.line(x, top, x, y, 1)

    # 页脚
    y += int(size * 1.4)
    if spec['dates_at'] == 'bottom':
        info_line(spec['dates'], y)
        y += int(size * 1.7)
    if w < 800:
        for s in spec['foot']:
            p.text(m, y, s, body, size - 4, max_w=w - 2 * m)
            y += int(size * 1.5)
    else:
        span = (w - 2 * m) / len(spec['foot'])
        for i, s in enumerate(spec['foot']):
            p.text(m + i * span, y, s, body, size - 2, max_w=span - 10)
        y += int(size * 1.7)
    if spec.get('name_again') == 'footer':
        x = p.text(m, y, words['name'], body, size - 4, field='pii', type='name')
        p.text(x + 8, y, '自助机打印', body, size - 4)
        y += int(size * 1.4)
    p.text(w / 2, min(y + 4, h - 18), '合成样张 仅供测试 非真实报告', body, 16, 'mm', fill=(120, 120, 120))

    im = p.im
    if spec.get('effect') == 'dots':  # 针式打印：字是一个个墨点，深浅不匀
        a = 255 - np.asarray(im).astype(np.float32)
        yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]]
        grid = np.where((yy % 3 == 0) | (xx % 3 == 0), .62, 1.0)
        fade = .78 + .22 * np.sin(xx / a.shape[1] * 6.28 + rng.uniform(0, 6))
        im = Image.fromarray((255 - a * (grid * fade)[..., None]).clip(0, 255).astype(np.uint8))
    return im, p.marks
