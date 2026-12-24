"""打分的程序自己也要对：故意给它看读错的，数得出来才算。"""
import copy

import numpy as np
from conftest import CBC, TODAY, evidence, sheet_tokens, token

from evaluate import model_only, score
from intake import report

CODES = ['WBC', 'NEUT%', 'NEUT#', 'RBC', 'HGB', 'HCT', 'MCV', 'MCH', 'MCHC', 'PLT']
XS = {'item': 100, 'result': 680, 'unit': 940, 'ref': 1120}


def answer_key():
    rows = []
    for i, (code, r) in enumerate(zip(CODES, CBC)):
        y = 300 + 50 * i
        box = lambda x: [[x, y], [x + 90, y], [x + 90, y + 30], [x, y + 30]]
        lo, hi = r[5].split('-')
        rows.append({'code': code, 'result': r[2], 'unit': r[4], 'low': lo, 'high': hi, 'boxes': {k: box(x) for k, x in XS.items()}})
    return {'image': 'x.jpg', 'layout': 'A', 'condition': '清楚', 'rows': rows, 'dates': {'sampled': '2026-12-01 08:05', 'reported': '2026-12-01 10:30'}, 'patient': {'name': '张样例', 'sex': '女'}}


def marks(change=None, drop=None, key=None):
    tokens = sheet_tokens(change=change)
    if drop:
        tokens = [t for t in tokens if not drop[0] < t['box'][0][1] < drop[1]]
    rep = report.build(evidence(tokens), TODAY)
    out = score.score_sheet('x', key or answer_key(), rep, np.eye(3))
    return out, score.summary(out, ['x'], draws=50)


def test_perfect_sheet():
    out, s = marks()
    assert (s['fields'], s['silent_errors'], s['read_right']['value'], s['need_look']['value']) == (42, 0, 1.0, 0.0)


def test_wrong_and_quiet_counts_as_silent():
    key = answer_key()
    key['rows'][9]['result'] = '96'          # 单子上是 96，程序读成 98，没提醒
    out, s = marks(key=key)
    assert s['silent_errors'] == 1 and s['silent_sheets'] == 1 and s['by_field']['result']['silent'] == 1
    assert s['silent_per_1000']['value'] == round(1000 / 42, 4)


def test_wrong_but_flagged_is_caught():
    key = answer_key()
    key['rows'][9]['result'] = '96'
    out, s = marks(change={(9, 2): {'score': .5}}, key=key)
    assert s['silent_errors'] == 0 and s['caught_errors'] == 1


def test_right_but_flagged_costs_a_look():
    _, s = marks(change={(9, 2): {'score': .5}})
    assert s['read_right']['value'] == 1.0 and s['need_look']['value'] == round(1 / 42, 4)


def test_lost_row_with_and_without_a_warning():
    _, s = marks(drop=(430, 470))           # 中间少一行：行距变大，会提醒
    assert s['lost_rows'] == 1 and s['silent_errors'] == 0 and s['caught_errors'] == 4
    _, s = marks(drop=(730, 770))           # 最后一行没了，没有提醒：4 个字段都算悄悄读错
    assert s['lost_rows'] == 1 and s['silent_errors'] == 4


def test_refused_sheet_counts_as_all_wrong_and_all_flagged():
    rep = report.build(evidence([{**t, 'score': .5} for t in sheet_tokens()]), TODAY)
    s = score.summary(score.score_sheet('x', answer_key(), rep, np.eye(3)), ['x'], draws=50)
    assert (s['fields'], s['read_right']['value'], s['need_look']['value'], s['silent_errors'], s['refused_sheets']) == (42, 0.0, 1.0, 0, 1)


def test_invented_row_counts():
    key = answer_key()
    del key['rows'][9]
    _, s = marks(key=key)
    assert s['extra_fields'] == 4 and s['silent_errors'] == 4


def test_a_lost_row_is_not_paired_with_a_made_up_one():
    """漏了一行、又多出一行，是两个错，不能凑成一对。"""
    tokens = [t for t in sheet_tokens() if not 430 < t['box'][0][1] < 470]
    tokens += [token(s, x, 800) for s, x in (('平均血小板体积', 100), ('MPV', 480), ('9.6', 680), ('fL', 940), ('7.0-11.0', 1120))]
    rep = report.build(evidence(tokens), TODAY)
    s = score.summary(score.score_sheet('x', answer_key(), rep, np.eye(3)), ['x'], draws=50)
    assert s['lost_rows'] == 1 and s['extra_fields'] == 4


def test_value_in_the_wrong_row_is_wrong():
    """位置对位置：数值本身出现在别的行，不能算读对。"""
    out, s = marks(change={(0, 2): '60.0', (1, 2): '6.00'})
    assert not [o for o in out if o['row'] in (0, 1) and o['field'] == 'result' and o['ok']]


def test_sign_and_unit_and_range_are_strict():
    want = {'code': 'CRP', 'result': '<0.5', 'unit': 'mg/L', 'low': None, 'high': '10'}
    assert score.right('result', {'value': '0.5', 'op': '<'}, want)
    assert not score.right('result', {'value': '0.5', 'op': ''}, want)
    assert score.right('result', {'value': '0.50', 'op': '<'}, want)
    assert score.right('ref', {'value': 'x', 'low': None, 'high': '10.0'}, want)
    assert not score.right('ref', {'value': 'x', 'low': '0', 'high': '10'}, want)
    assert not score.right('unit', {'value': 'g/L'}, want)


def test_dates_are_scored():
    key = answer_key()
    key['dates']['reported'] = '2026-12-01 10:31'
    _, s = marks(key=key)
    assert s['by_field']['date_reported']['silent'] == 1


def test_model_only_answers_are_paired_by_item():
    key = answer_key()
    rows = [[r[0], r[2], r[4], r[5]] for r in CBC]
    text = '{"rows": %s, "sampled": "2026-12-01 08:05", "reported": "2026-12-01 10:30"}' % __import__('json').dumps(rows[1:], ensure_ascii=False)
    out = model_only.score_sheet('x', key, model_only.as_report(text))
    s = score.summary(out, ['x'], draws=50)
    assert s['lost_rows'] == 1 and s['silent_errors'] == 4 and s['by_field']['result']['right'] == 9
    cut = model_only.as_report(text[:200])   # 没写完的回答也能救出前几行
    assert cut['rows'] and cut['dates']['sampled']['why'] == ['empty']


def test_blank_from_the_model_is_a_warning():
    rep = model_only.as_report('{"rows": [["白细胞计数", "", "10^9/L", "3.5-9.5"]], "sampled": "", "reported": ""}')
    assert rep['rows'][0]['fields']['result']['why'] == ['empty'] and not rep['rows'][0]['fields']['ref']['why']


def test_scorer_does_not_change_its_input():
    key = answer_key()
    before = copy.deepcopy(key)
    marks(key=key)
    assert key == before
