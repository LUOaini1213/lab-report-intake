import datetime
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TODAY = datetime.date(2026, 12, 24)


def token(text, x, y, h=30, score=.99, **more):
    """假装识别出来的一段文字：左上角在 (x, y)，宽度按字数估。第二、三遍默认读得一样。"""
    from intake.parse import width
    w = sum(width(c) for c in text) * h * .5
    t = {'text': text, 'score': score, 'box': [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], 'color': 0.0, 'strike': 0.0, 'uneven': 1.0,
         'again': [[text, score], [text, score]]}
    t.update(more)
    return t


HEAD = ['项目名称', '缩写', '结果', '提示', '单位', '参考范围']
XS = [100, 480, 680, 820, 940, 1120]
CBC = [['白细胞计数', 'WBC', '6.00', '', '10^9/L', '3.5-9.5'], ['中性粒细胞百分比', 'NEUT%', '60.0', '', '%', '40.0-75.0'], ['中性粒细胞绝对值', 'NEUT#', '3.60', '', '10^9/L', '1.8-6.3'],
       ['红细胞计数', 'RBC', '4.50', '', '10^12/L', '3.8-5.1'], ['血红蛋白', 'HGB', '130', '', 'g/L', '115-150'], ['红细胞压积', 'HCT', '38.0', '', '%', '35.0-45.0'],
       ['平均红细胞体积', 'MCV', '84.4', '', 'fL', '82.0-100.0'], ['平均红细胞血红蛋白含量', 'MCH', '28.9', '', 'pg', '27.0-34.0'],
       ['平均红细胞血红蛋白浓度', 'MCHC', '342', '', 'g/L', '316-354'], ['血小板计数', 'PLT', '98', '↓', '10^9/L', '125-350']]


def sheet_tokens(rows=CBC, head=HEAD, xs=XS, pitch=50, change=None, top=300):
    """摆出一张单栏的单子。change: {(行, 列): 要换掉的内容}，内容可以是字，也可以是 token 的额外属性。"""
    out = [token('示例市虚构第一人民医院检验报告单', 300, 40), token('姓名：张样例', 100, 120), token('性别：女', 420, 120), token('年龄：45岁', 640, 120),
           token('门诊号：0000123456', 860, 120), token('联系电话：10012345678', 100, 170)]
    out += [token(h, x, top - 60) for h, x in zip(head, xs)]
    for i, r in enumerate(rows):
        for j, text in enumerate(r):
            extra = (change or {}).get((i, j), {})
            if isinstance(extra, str):
                text, extra = extra, {}
            text = extra.pop('text', text) if extra else text
            if text:
                out.append(token(text, xs[j], top + i * pitch, **extra))
    y = top + len(rows) * pitch + 60
    return out + [token('采样时间：2026-12-01 08:05', 100, y), token('报告时间：2026-12-01 10:30', 700, y), token('检验者：检验员乙', 100, y + 50)]


def evidence(tokens):
    return {'tokens': tokens, 'H': [[1, 0, 0], [0, 1, 0], [0, 0, 1]], 'size': [1400, 1200], 'sharpness': 900.0, 'stamp': 0.0}


@pytest.fixture
def build():
    from intake import report

    def go(tokens=None, **kw):
        return report.build(evidence(tokens or sheet_tokens()), TODAY, **kw)
    return go


def by_code(rep):
    return {r['code']: r for r in rep['rows']}


@pytest.fixture
def fake_reader():
    """不真的识别，直接给出一张摆好的单子。"""
    import numpy as np

    from intake import pipeline

    def read(data, today, use_model):
        ev = evidence(sheet_tokens(change={(0, 2): {'score': .5}}))
        rep = pipeline.from_evidence(ev, TODAY)
        rep['advice'], rep['seconds'] = [], 1.0
        pipeline.place(rep, ev['H'], 1400, 1200)
        return rep, ev, np.full((1200, 1400, 3), 255, np.uint8)
    return read
