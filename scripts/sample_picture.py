"""拼一张样张图 docs/img/samples.jpg：第二次考试卷里六种拍照情况各一张，让人一眼看到单子长什么样。"""
import json
import pathlib

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[1]
PICK = {'歪斜': 'exam2_012', '模糊（这张拒读）': 'exam2_024', '阴影': 'exam2_034', '盖章遮挡': 'exam2_042', '手写改数': 'exam2_054', '没见过的版式': 'exam2_017'}
W, H = 560, 430

if __name__ == '__main__':
    truth = {t['image'][:-4]: t for t in json.loads((ROOT / 'data/exam2/truth.json').read_text(encoding='utf-8'))}
    page = Image.new('RGB', (3 * W + 40, 2 * (H + 44) + 20), (238, 243, 244))
    d = ImageDraw.Draw(page)
    f = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 22)
    for k, (label, name) in enumerate(PICK.items()):
        img = cv2.imdecode(np.fromfile(str(ROOT / 'data/exam2/img' / f'{name}.jpg'), np.uint8), 1)
        # 把姓名、号码、电话遮住：虽然都是编的，公开的图也照规矩来
        for p in truth[name]['pii']:
            q = np.array(p['poly'])
            c = q.mean(0)
            cv2.fillPoly(img, [np.round(c + (q - c) * [1.05, 1.3]).astype(np.int32)], (70, 70, 70))
        h, w = img.shape[:2]
        s = W / w
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)[:H]
        x, y = 10 + (k % 3) * (W + 10), 10 + (k // 3) * (H + 44)
        d.text((x + 4, y + 4), label, font=f, fill=(23, 38, 43))
        page.paste(Image.fromarray(img[:, :, ::-1]), (x, y + 38))
    out = ROOT / 'docs/img/samples.jpg'
    out.parent.mkdir(parents=True, exist_ok=True)
    page.save(out, quality=82)
    print(out, out.stat().st_size // 1024, 'KB', page.size)
