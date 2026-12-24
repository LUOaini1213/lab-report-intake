"""按 docs/scoring.md 给一批单子打分。

对照的办法只看位置：标准答案里每一行画在哪里是知道的，搬到拉平后的图上，找最近的那一行来比。
这样"读错"和"读到别的行去了"不会混在一起。
"""
import json
import pathlib
from decimal import Decimal

import numpy as np

from intake import imaging, parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIELDS = ['item', 'result', 'unit', 'ref']


def truth(split):
    return {t['image'][:-4]: t for t in json.loads((ROOT / 'data' / split / 'truth.json').read_text(encoding='utf-8'))}


def right(field, got, want):
    """一个字段读对没有。got 是程序的字段，want 是标准答案的一行。"""
    if field == 'item':
        return got.get('value') == want['code']
    if field == 'result':
        op = want['result'][0] if want['result'][0] in '<>≤≥' else ''
        return got.get('value') is not None and got.get('op', '') == op and Decimal(got['value']) == Decimal(want['result'].lstrip('<>≤≥'))
    if field == 'unit':
        return got.get('value') == want['unit']
    n = parse.number
    return got.get('value') is not None and n(got.get('low')) == n(want['low']) and n(got.get('high')) == n(want['high'])


def is_empty(field, got):
    return got.get('value') in (None, '')


def pair_up(t, report, H):
    """标准答案的行和程序的行一一配对。返回 [(标准行号, 程序行 或 None, 该行在拉平图上的高度, 左右位置)]。"""
    spots = []
    for r in t['rows']:
        q = [imaging.move_points(r['boxes'][f], H) for f in ('ref', 'result') if f in r['boxes']]
        spots.append((float(np.mean([p[:, 1].mean() for p in q])), float(np.mean([p[:, 0].mean() for p in q])), float(np.ptp(q[0][:, 1]))))
    pairs, used = [], set()
    options = []
    # 左右双栏时，要落在同一栏里才算同一行
    wide = {}
    for r in report['rows']:
        xs = [p[0] for f in r['fields'].values() if f.get('box') for p in f['box']]
        if xs:
            lo, hi = wide.get(r.get('block', 0), (float('inf'), float('-inf')))
            wide[r.get('block', 0)] = (min(lo, *xs), max(hi, *xs))
    for i, (y, x, h) in enumerate(spots):
        for j, r in enumerate(report['rows']):
            boxes = [f['box'] for k, f in r['fields'].items() if f.get('box') and k != 'item'] or [f['box'] for f in r['fields'].values() if f.get('box')]
            if not boxes:
                continue
            ry = float(np.median([np.mean([p[1] for p in b]) for b in boxes]))
            lo, hi = wide[r.get('block', 0)]
            gap = max(lo - x, x - hi, 0)
            if abs(ry - y) < .75 * h and gap < 2 * h:
                options.append((abs(ry - y) + .02 * gap, i, j))
    taken = {}
    for _, i, j in sorted(options):
        if i not in taken and j not in used:
            taken[i] = j
            used.add(j)
    for i, (y, x, h) in enumerate(spots):
        pairs.append((i, report['rows'][taken[i]] if i in taken else None, y, x))
    extra = [r for j, r in enumerate(report['rows']) if j not in used]
    return pairs, extra


def score_sheet(name, t, report, H):
    """一张单子的逐字段结局。每条：{image, row, field, ok, look, got, want, why}。"""
    out = []
    if report.get('refused'):   # 整张拒读：一个数也没给，全部字段算"没读出来，提醒了"
        for i, want in enumerate(t['rows']):
            out += [{'image': name, 'row': i, 'field': f, 'want': None, 'ok': False, 'look': True, 'got': None, 'why': ['拒读']} for f in FIELDS]
        return out + [{'image': name, 'row': None, 'field': 'date_' + r, 'want': t['dates'][r], 'ok': False, 'look': True, 'got': None, 'why': ['拒读']} for r in ('sampled', 'reported')]
    pairs, extra = pair_up(t, report, H)
    ys = sorted(p[2] for p in pairs)
    pitch = float(np.median(np.diff(ys))) if len(ys) > 2 else 40.0
    pitch = max(pitch, 12.0)
    for i, row, y, x in pairs:
        want = t['rows'][i]
        near_gap = any(abs(g['y'] - y) <= 1.5 * max(pitch, 20) for g in report['gaps'])
        for f in FIELDS:
            shown = {'item': want['code'], 'result': want['result'], 'unit': want['unit'], 'ref': [want['low'], want['high']]}[f]
            base = {'image': name, 'row': i, 'field': f, 'want': shown}
            if row is None:
                out.append({**base, 'ok': False, 'look': near_gap, 'got': None, 'why': ['漏行提醒'] if near_gap else [], 'lost_row': True})
                continue
            got = row['fields'][f]
            value = [got.get('low'), got.get('high')] if f == 'ref' else (got.get('op') or '') + got['value'] if f == 'result' and got.get('value') else got.get('value')
            out.append({**base, 'ok': bool(right(f, got, want)), 'look': bool(got['why']), 'got': value, 'why': got['why']})
    for r in extra:
        for f in FIELDS:
            got = r['fields'][f]
            if not is_empty(f, got):
                out.append({'image': name, 'row': None, 'field': f, 'want': None, 'ok': False, 'look': bool(got['why']), 'got': got.get('value'), 'why': got['why'], 'extra': True})
    for role in ('sampled', 'reported'):
        got = report['dates'][role]
        out.append({'image': name, 'row': None, 'field': 'date_' + role, 'want': t['dates'][role], 'ok': got.get('value') == t['dates'][role], 'look': bool(got['why']), 'got': got.get('value'), 'why': got['why']})
    return out


def patient_fields(t, report):
    """姓名、性别、年龄、证件号、电话单独算。"""
    out = {}
    for k, want in t['patient'].items():
        got = report['patient'].get(k)
        out[k] = {'want': want, 'got': got and got['value'], 'ok': bool(got and got['value'] == want), 'look': bool(not got or got['why'])}
    return out


def summary(outcomes, sheets, rng_seed=7, draws=2000):
    """总分。比例的 95% 区间按整张单子重抽样。"""
    real = [o for o in outcomes if not o.get('extra')]
    silent = [o for o in outcomes if not o['ok'] and not o['look']]
    per = {s: [0, 0, 0, 0] for s in sheets}  # 字段数、读对、要看、悄悄错
    for o in outcomes:
        c = per[o['image']]
        if not o.get('extra'):
            c[0] += 1
            c[1] += o['ok']
            c[2] += o['look']
        c[3] += (not o['ok'] and not o['look'])
    a = np.array(list(per.values()), float)
    rng = np.random.default_rng(rng_seed)
    pick = rng.integers(0, len(a), (draws, len(a)))
    tot = a[pick].sum(1)

    def ratio(col, scale=1.0):
        n = a[:, 0].sum()
        q = np.percentile(tot[:, col] / tot[:, 0] * scale, [2.5, 97.5])
        return {'value': round(a[:, col].sum() / n * scale, 4), 'ci95': [round(float(q[0]), 4), round(float(q[1]), 4)]}

    given = [o for o in real if o['why'] != ['拒读']]   # 没拒读的单子上的字段
    return {
        'sheets': len(sheets), 'fields': len(real), 'silent_errors': len(silent), 'fields_given': len(given),
        'right_when_given': round(sum(o['ok'] for o in given) / len(given), 4) if given else None,
        'look_when_given': round(sum(o['look'] for o in given) / len(given), 4) if given else None,
        'silent_sheets': len({o['image'] for o in silent}),
        # 一张都没中招，也不等于不会错：按整张算，真实的中招比例有九成五的把握低于这个数
        'silent_sheets_upper95': round(1 - .05 ** (1 / len(sheets)), 4) if not silent else None,
        'silent_per_1000': ratio(3, 1000), 'read_right': ratio(1), 'need_look': ratio(2),
        'looks_per_sheet': round(sum(o['look'] for o in real) / len(sheets), 1),
        'caught_errors': sum(not o['ok'] and o['look'] for o in real),
        'extra_fields': sum(bool(o.get('extra')) for o in outcomes),
        'lost_rows': sum(bool(o.get('lost_row')) for o in outcomes) // 4,
        'refused_sheets': len({o['image'] for o in outcomes if o['why'] == ['拒读']}),
        'by_field': {f: {'fields': sum(o['field'] == f for o in real), 'right': sum(o['ok'] for o in real if o['field'] == f),
                         'look': sum(o['look'] for o in real if o['field'] == f), 'silent': sum(o['field'] == f for o in silent)}
                     for f in FIELDS + ['date_sampled', 'date_reported']},
    }
