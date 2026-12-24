"""真的跑一遍识别模型（装好依赖就能跑，不用大模型、不用联网）。"""
import json
import pathlib

import cv2
import numpy as np
from conftest import TODAY

from evaluate.run import load_evidence
from intake import evidence, imaging, ocr, report

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_98_is_not_turned_into_86():
    """识别软件自带的逐行方向判断，会把"↓98"当成倒着的字转过来，读成"86↑"。这里不用它。"""
    gray = cv2.imread(str(ROOT / 'tests/data/down98.png'), 0)
    if gray is None:   # Windows 上路径里有中文时 imread 打不开
        gray = cv2.imdecode(np.fromfile(str(ROOT / 'tests/data/down98.png'), np.uint8), 0)
    usual, _ = ocr.engine()(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR), use_cls=True)
    assert any('86' in r[1] for r in usual), '坑还在：自带的做法会读成 86'
    ours = [t for t, _ in ocr.read_crops([ocr.crop(gray, b) for b in ocr.find_text(gray)])]
    assert any('98' in t for t in ours) and not any('86' in t for t in ours)


def same_table(a, b):
    row = lambda r: [r['code'], *[r['fields'][k].get('value') for k in ('result', 'unit')], r['fields']['ref'].get('low'), r['fields']['ref'].get('high')]
    return [row(r) for r in a['rows']] == [row(r) for r in b['rows']]


def test_reading_a_sheet_again_gives_the_saved_result():
    kept = load_evidence('dev', 'dev_009')
    again = evidence.gather(imaging.load((ROOT / 'data/dev/img/dev_009.jpg').read_bytes()))
    old, new = [t['text'] for t in kept['tokens']], [t['text'] for t in again['tokens']]
    assert len(set(old) & set(new)) >= .95 * len(set(old))      # 换一种处理器，个别字的把握会差一点
    assert same_table(report.build(kept, TODAY), report.build(again, TODAY))


def test_sideways_and_upside_down_photos_are_turned_back():
    img = imaging.load((ROOT / 'data/dev/img/dev_009.jpg').read_bytes())
    small = cv2.resize(img, None, fx=.8, fy=.8, interpolation=cv2.INTER_AREA)
    upright = {t['text'] for t in ocr.read_page(small)['tokens']}
    for turn in (cv2.ROTATE_180, cv2.ROTATE_90_CLOCKWISE):
        got = {t['text'] for t in ocr.read_page(cv2.rotate(small, turn))['tokens']}
        assert len(got & upright) > .7 * len(upright)
    assert json.dumps(sorted(upright), ensure_ascii=False).count('10^9/L') or any('10' in t for t in upright)
