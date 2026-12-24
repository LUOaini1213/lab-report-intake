"""检查：读得牢不牢、数合不合理、单子自己对不对得上账。每条只给理由，不改数。

算术核对的道理：血常规和生化里有些项目是仪器用别的项目算出来的，例如
  红细胞压积 = 红细胞 × 平均体积；总蛋白 = 白蛋白 + 球蛋白；五种白细胞的百分比加起来是 100。
读错一个数，账就对不上。印出来的数都四舍五入过，所以按"每个数可能的上下限"来对，不设拍脑袋的误差。
"""
import datetime
from decimal import Decimal

from .names import BY_CODE

WHY = {
    'low_score': '字迹没看清',
    'reads_differ': '两遍读出来不一样',
    'ink': '上面压着印章或笔迹',
    'strike': '像是被划掉过',
    'uneven': '有一位数字的大小或粗细不一样，可能描改过',
    'two_numbers': '这一格不止一个数',
    'extra_text': '这一格还有没认出来的字',
    'tail_arrow': '头上或末尾的 1 像是箭头，不是数字，请对一眼',
    'repaired': '把字母当数字读的，要核对',
    'missing': '没读到',
    'name_unknown': '词表里没有这个项目名',
    'name_close': '项目名和词表差一点',
    'name_conflict': '中文名和缩写对不上',
    'model': '规则没认出来，由大模型填的',
    'dup': '同一个项目出现了两次',
    'unit_unknown': '单位没认出来',
    'unit_guess': '单位没读清，先按这个项目常用的填',
    'unit_not_usual': '这个项目一般不用这个单位',
    'range_bad': '参考范围的上下限不对劲',
    'range_odd': '参考范围和这个项目常见的差了好几倍，可能丢了小数点',
    'unit_unchecked': '项目没认准，单位没法核对',
    'impossible': '这个数不可能出现，多半读错了',
    'far': '结果离参考范围很远，请对一眼原图',
    'decimal': '可能丢了小数点',
    'arrow_mismatch': '单子上的箭头和数值对不上',
    'no_arrow': '按数值算不在范围内，但没看到箭头',
    'sum': '和同一张单子上别的项目对不上账',
    'date_order': '报告时间早于采样时间',
    'date_future': '日期在今天之后',
    'date_old': '这张单子是半年以前的',
    'date_missing': '没找到日期',
    'date_partial': '只读到日期，没读到时分',
}

DIFF = ['NEUT', 'LYMPH', 'MONO', 'EO', 'BASO']


def _mul(a, b):
    return a[0] * b[0], a[1] * b[1]


def _div(a, b):
    return (a[0] / b[1], a[1] / b[0]) if b[0] > 0 else (0.0, float('inf'))


def _add(*xs):
    return sum(x[0] for x in xs), sum(x[1] for x in xs)


def _scale(a, k):
    return a[0] * k, a[1] * k


# (要用到的项目, 用区间算出应有的值, 被核对的项目)
RELATIONS = [
    *[((x + '%', 'WBC'), lambda p, w: _scale(_mul(p, w), .01), x + '#') for x in DIFF],
    (tuple(x + '%' for x in DIFF), _add, 100.0),
    (tuple(x + '#' for x in DIFF), _add, 'WBC'),
    (('RBC', 'MCV'), lambda r, v: _scale(_mul(r, v), .1), 'HCT'),
    (('HGB', 'RBC'), _div, 'MCH'),
    (('HGB', 'HCT'), lambda h, c: _scale(_div(h, c), 100), 'MCHC'),
    (('PLT', 'MPV'), lambda p, m: _scale(_mul(p, m), 1e-4), 'PCT'),
    (('ALB', 'GLB'), _add, 'TP'),
    (('ALB', 'GLB'), _div, 'A/G'),
    (('DBIL', 'IBIL'), _add, 'TBIL'),
]
SLACK = .004  # 仪器内部多留一两位小数，再放宽千分之四


def _interval(text, percent_like=False):
    """印成 4.52 的数，真值在 4.515 到 4.525 之间。"""
    d = Decimal(text)
    half = Decimal(1).scaleb(d.as_tuple().exponent) / 2
    lo, hi = float(max(d - half, Decimal(0))), float(d + half)
    return (lo * 100, hi * 100) if percent_like else (lo, hi)


def _holds(values, relation):
    inputs, f, target = relation
    want = f(*[values[c] for c in inputs])
    have = (target, target) if isinstance(target, float) else values[target]
    slack = SLACK * max(abs(want[1]), abs(have[1]))
    return want[0] - slack <= have[1] and have[0] <= want[1] + slack


def arithmetic(rows):
    """返回 (对不上账的项目代号, 被账目牢牢证实的项目代号)。

    "证实"的意思是：把这个数改动百分之三，账就对不上了。
    """
    values = {}
    for r in rows:
        f = r['fields']
        if r['code'] and f['result'].get('value') and not f['result'].get('op'):
            if r['code'] in values:
                return set(), set()  # 有重复项目，先让人处理重复
            values[r['code']] = _interval(f['result']['value'], r['code'] == 'HCT' and f['unit'].get('value') == 'L/L')
    bad, good, broken = set(), set(), []
    for rel in RELATIONS:
        members = list(rel[0]) + ([rel[2]] if isinstance(rel[2], str) else [])
        if any(m not in values for m in members):
            continue
        if _holds(values, rel):
            for m in members:
                moved = [{**values, m: _scale(values[m], k)} for k in (.97, 1.03)]
                if not any(_holds(v, rel) for v in moved):
                    good.add(m)
        else:
            broken.append(members)
    for members in broken:
        doubtful = [m for m in members if m not in good]
        bad.update(doubtful or members)
    return bad, good - bad


def level(value, low, high):
    """和单子上印的范围比：H 高于上限，L 低于下限，N 在范围内。不是诊断。"""
    if value is None or (low is None and high is None):
        return None
    v = Decimal(value)
    if low is not None and v < Decimal(low):
        return 'L'
    if high is not None and v > Decimal(high):
        return 'H'
    return 'N'


def _decimals(text):
    return len(text.split('.')[1]) if '.' in text else 0


def check_row(r, prints_arrows):
    """单看一行。理由直接加进对应字段的 why。"""
    f, code = r['fields'], r['code']
    result, unit, ref = f['result'], f['unit'], f['ref']
    v, low, high = result.get('value'), ref.get('low'), ref.get('high')
    point = BY_CODE[code]['point'] if code else ''
    if code:   # 印的范围和这个项目常见的差三倍以上：多半是小数点丢了（137.0-147.0 读成 1370-1470）
        scale = .01 if unit.get('value') == 'L/L' else 1
        for printed, usual in zip((low, high), BY_CODE[code]['usual']):
            if printed and usual and Decimal(printed) > 0 and not 1 / 3 <= float(printed) / (usual * scale) <= 3:
                ref['why'].append('range_odd')
    elif unit.get('value'):
        unit['why'].append('unit_unchecked')
    if low and high:
        if Decimal(low) >= Decimal(high) or (_decimals(low) != _decimals(high) and Decimal(low) != 0):
            ref['why'].append('range_bad')
    if point == 'both' and (low or high) and '.' not in (low or '') + (high or ''):
        ref['why'].append('range_bad')      # 钾的范围不会是 35-53，是 3.5-5.3 丢了小数点
    if code and unit.get('value') is not None and unit['value'] not in BY_CODE[code]['units']:
        unit['why'].append('unit_not_usual')
    r['level'] = level(v, low, high)
    if result.get('op') and r['level'] == 'N':
        r['level'] = 'N'
    if v is None:
        return
    x = Decimal(v)
    limits = BY_CODE[code]['units'].get(unit.get('value')) if code else None
    if limits and not Decimal(str(limits[0])) <= x <= Decimal(str(limits[1])):
        result['why'].append('impossible')
    elif high and Decimal(high) > 0 and x > 3 * Decimal(high) or low and x < Decimal(low) / 3:
        result['why'].append('far')
        ref['why'].append('far')       # 错的也可能是范围，两格都看
    if '.' not in v and (point or '.' in (low or '') + (high or '')) or len(v) > 1 and v[0] == '0' and v[1] != '.':
        result['why'].append('decimal')     # 该带小数的没带，或者读成 096 这样
    if prints_arrows and r['level']:
        mark = r['flag']
        if r['level'] == 'N' and mark or mark in 'HL' and mark and mark != r['level']:
            result['why'].append('arrow_mismatch')
        elif r['level'] != 'N' and not mark:
            result['why'].append('no_arrow')


def check_dates(dates, today):
    """采样、报告时间：有没有、先后对不对、是不是在今天之后、是不是太旧。"""
    for d in dates.values():
        if d.get('value') is None:
            d['why'].append('date_missing')
    a, b = dates['sampled'].get('value'), dates['reported'].get('value')
    for d in (dates['sampled'], dates['reported']):
        if d.get('value'):
            day = datetime.date.fromisoformat(d['value'][:10])
            if day > today:
                d['why'].append('date_future')
            elif (today - day).days > 183:
                d['why'].append('date_old')
    if a and b and b[:min(len(a), len(b))] < a[:min(len(a), len(b))]:
        dates['sampled']['why'].append('date_order')
        dates['reported']['why'].append('date_order')


def check_all(report, today, use_arithmetic=True):
    rows = report['rows']
    seen = {}
    for r in rows:
        if r['code']:
            seen.setdefault(r['code'], []).append(r)
    for same in seen.values():
        if len(same) > 1:
            for r in same:
                r['fields']['item']['why'].append('dup')
                r['fields']['result']['why'].append('dup')
    for r in rows:
        check_row(r, report['prints_arrows'])
    if use_arithmetic:
        bad, good = arithmetic(rows)
        for r in rows:
            why = r['fields']['result']['why']
            if r['code'] in bad:
                why.append('sum')
            elif r['code'] in good:
                # 账目证实了这个数：只因为"字迹没看清"的提醒可以撤掉；有笔迹、箭头不符这类的不撤
                r['confirmed'] = True
                r['fields']['result']['why'] = [w for w in why if w not in ('low_score', 'reads_differ')]
    check_dates(report['dates'], today)
    return report
