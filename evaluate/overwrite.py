"""专门考一件最难察觉的事：有人用黑笔，直接在印好的一位数字上描改。

没有别的颜色，没有划线，识别往往还能认成一个好好的数。考试卷里这种情形只有几处，说明不了问题，
这里另外画 1,400 个数：900 个被描改，500 个没动过，看程序有没有起疑心。
原来只画 400 个，误报的比例碰巧偏低，后来加多了（记在 docs/scoring.md 的改动记录里）。需要本机的字体，所以结果存好，不在自动检查里重跑。

    python -m evaluate.overwrite
"""
import json
import pathlib
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw

from evaluate.run import fingerprint
from intake import evidence, ocr, parse, report
from synth.render import font

ROOT = pathlib.Path(__file__).resolve().parents[1]
PRINT = ['song', 'yahei', 'deng', 'nsong', 'hei', 'fang', 'kai', 'notosans']
HAND = ['hand1', 'hand2', 'hand3', 'hand4']


def one(rng, change):
    face, size = font(str(rng.choice(PRINT)), int(rng.integers(22, 27))), 0
    digits = int(rng.integers(0, 3))
    old = f'{rng.uniform(1, 400) if digits < 2 else rng.uniform(.1, 30):.{digits}f}'
    im = Image.new('RGB', (260, 64), (245, 244, 240))
    d = ImageDraw.Draw(im)
    d.text((30, 32), old, font=face, fill=(25, 25, 28), anchor='lm')
    x0, y0, x1, y1 = d.textbbox((30, 32), old, font=face, anchor='lm')
    new = old
    if change:
        i = int(rng.choice([k for k, c in enumerate(old) if c.isdigit()]))
        c = str((int(old[i]) + int(rng.integers(1, 10))) % 10)
        new = old[:i] + c + old[i + 1:]
        pen = font(HAND[int(rng.integers(4))], int((y1 - y0) * 1.5))
        for dx in (0, 1):
            d.text((x0 + (x1 - x0) / len(old) * (i + .5) + dx, (y0 + y1) / 2), c, font=pen, fill=(30, 30, 35), anchor='mm')
    a = cv2.GaussianBlur(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), float(rng.uniform(.3, .8)))
    a = (a + rng.normal(0, 3, a.shape)).clip(0, 255).astype(np.uint8)[max(0, y0 - 6):y1 + 7, x0 - 7:x1 + 9]
    return cv2.resize(a, None, fx=1.3, fy=1.3, interpolation=cv2.INTER_CUBIC), old, new


def look(gray):
    """和正式流程一样：读三遍，量高低和粗细，再看会不会标出来。"""
    third = cv2.resize(gray, None, fx=1.25, fy=1, interpolation=cv2.INTER_CUBIC)
    (text, score), again, wide = ocr.read_crops([gray, cv2.copyMakeBorder(gray, 3, 3, 5, 5, cv2.BORDER_REPLICATE), third])
    token = {'text': text, 'score': score, 'box': [[0, 0], [gray.shape[1], 0], [gray.shape[1], gray.shape[0]], [0, gray.shape[0]]], 'color': 0.0,
             'strike': evidence.strike(gray), 'uneven': evidence.uneven(gray), 'thick': evidence.thick(gray), 'again': [list(again), list(wide)]}
    from intake.extract import split
    f = report.result_field(split(token))
    return f.get('value'), bool(f['why'])


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    rng = np.random.default_rng(20261225)
    n = {'changed': 900, 'untouched': 500}
    out = {'fingerprint': fingerprint()}     # 是哪一版识别程序考的
    for name, count in n.items():
        rows = [(*one(rng, name == 'changed'),) for _ in range(count)]
        seen = [look(r[0]) for r in rows]
        same = lambda a, b: a is not None and parse.number(a) == parse.number(b)
        quiet = [(r, s) for r, s in zip(rows, seen) if not s[1]]
        out[name] = {'numbers': count, 'noticed': count - len(quiet), 'quiet_but_right': sum(same(s[0], r[2]) for r, s in quiet), 'quiet_and_wrong': sum(not same(s[0], r[2]) for r, s in quiet)}
        print(name, out[name])
    (ROOT / 'results/overwrite.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
