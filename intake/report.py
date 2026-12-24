"""把证据变成一份待确认的录入单：每个字段有值、有原图位置、有把握程度、有"为什么要人看"。"""
import datetime
import re

from . import checks, extract, names, parse, privacy

SCORE_MIN = {'result': .93, 'ref': .90, 'unit': .75, 'item': .80, 'date': .90}
# 按先后算：同时印了报告时间和审核时间的，用报告时间
DATE_WORDS = {'sampled': ['采样', '采集', '采血', '抽血', '取样', '抽样', '留样'], 'reported': ['报告', '出具', '签发', '发布', '发放', '出单', '结果时间', '审核']}


def blank():
    return {'text': '', 'value': None, 'box': None, 'score': 0.0, 'why': ['missing']}


def same_kind_again(piece):
    """第二、三遍读同一段文字，在同一个位置上读到了什么。返回文字列表，读不出这一类就给 None。"""
    first = [p for p in extract.split(piece.token) if p.kind == piece.kind]
    k = next((i for i, p in enumerate(first) if p.text == piece.text and abs(p.x0 - piece.x0) < 1), 0)
    out = []
    for text, _ in piece.token.get('again', []):
        ps = [p for p in extract.split({**piece.token, 'text': text}) if p.kind == piece.kind] if text.strip() else []
        out.append(ps[k].text if k < len(ps) else None)
    return out


def base_field(piece, kind, normal):
    """一块文字变成字段：定值、记位置，两遍读数不一样或识别分低就写上理由。"""
    f = {'text': piece.text, 'box': [[round(x, 1), round(y, 1)] for x, y in piece.box], 'score': piece.token['score'], 'why': []}
    if f['score'] < SCORE_MIN[kind]:
        f['why'].append('low_score')
    mine = normal(piece.text)
    again = same_kind_again(piece)
    if any((normal(t) if t else None) != mine for t in again):
        f['why'].append('reads_differ')
        f['again'] = [t for t in again if t]
    return f


def pen_marks(f, piece):
    """笔和印章留下的痕迹。界线取自调试卷：没盖章没涂改的单子上，彩色墨水是 0，清楚的数字量不出横线。"""
    t = piece.token
    if t.get('color', 0) > .005:
        f['why'].append('ink')
    if t.get('strike', 0) > .35:
        f['why'].append('strike')
    if t.get('uneven', 1) > 1.19 and piece.whole or t.get('thick', 1) > 1.335:
        f['why'].append('uneven')


def arrow_read_as_one(piece, f, ref):
    """数字头上或末尾的 1 其实是箭头吗：看它和旁边的数字空开多远（见 evidence.edge_gaps）。是就去掉，并标"要人看"。

    两个 1 连着（11.9、2.11）本来就空得开，量不准：数值在参考范围里就当它没事，不在范围里才当箭头处理。
    """
    first, last = piece.token.get('gaps', (0, 0))
    v = f.get('value')
    if not piece.whole or piece.kind != 'number' or not v or len(v) < 2:
        return
    inside = checks.level(v, ref.get('low'), ref.get('high')) == 'N'
    # 界线取自调试卷：末尾真的 1 最大 0.315、箭头最小 0.35；开头真的 1 最大 0.35、箭头最小 0.54
    if v[-1] == '1' and v[-2] != '.' and last > .33 and (v[-2] != '1' or last > .45 and not inside):
        f['value'] = v[:-1]
    elif v[0] == '1' and v[1] != '.' and first > .45 and (v[1] != '1' or not inside):
        f['value'] = v[1:]
    else:
        return
    f['why'].append('tail_arrow')


def result_field(cell):
    nums = [p for p in cell if p.kind in ('number', 'bound')]
    if not nums:
        return blank()
    p = nums[0]
    norm = lambda s: (lambda v: v and (v[0], parse.number(v[1])))(parse.value(s))
    f = base_field(p, 'result', norm)
    op, digits, sure = parse.value(p.text)
    f.update(op=op, value=digits)
    if not sure:
        f['why'].append('repaired')
    pen_marks(f, p)
    if len(nums) > 1:
        f['why'].append('two_numbers')
    if any(q.kind in ('text', 'range') and (q.token['score'] > .55 or not q.whole) for q in cell):
        f['why'].append('extra_text')
    return f


def unit_field(cell, code):
    ps = [p for p in cell if p.kind == 'unit'] or [p for p in cell if p.kind in ('text', 'number', 'seq')]
    allowed = names.BY_CODE[code]['units'] if code else {}
    if not ps:
        if '' in allowed:
            return {'text': '', 'value': '', 'box': None, 'score': 1.0, 'why': []}
        f = blank()
        f['why'] = ['missing']
        return guess_unit(f, allowed)
    p = ps[0]
    f = base_field(p, 'unit', lambda s: parse.unit(s)[0])
    f['value'], sure = parse.unit(p.text)
    power = p.token.get('power')
    if power and '10' in parse.clean(p.text).replace('O', '0').replace('o', '0'):
        digits, score = parse.clean(power[0][0]), power[0][1]
        if score >= .9 and digits in ('9', '12'):  # 小指数单独放大读出来了，以它为准
            f['value'], sure = f'10^{digits}/L', True
            f['why'] = []
    if f['value'] == '10^?/L' or f['value'] is None:
        votes = [parse.unit(t)[0] for t, _ in p.token.get('again', [])]
        clear = [u for u in votes if u in allowed]
        if clear and len(set(votes) - {None, '10^?/L'}) == 1:
            f['value'] = clear[0]
            f['why'] = [] if len(clear) >= 2 else ['reads_differ']   # 另外两遍都读成同一个常用单位，三票里占两票
        else:
            f['value'], f['why'] = None, ['unit_unknown']
            return guess_unit(f, allowed)
    elif sure and f['value'] in allowed:
        # 读出来的正好是这个项目的常用单位：碰巧错成这样几乎不可能，识别分低、另两遍没读全都不打扰人；
        # 只有另一遍读成了这个项目的另一种单位（42% 和 0.42 L/L），才算分歧
        votes = {parse.unit(t)[0] for t, _ in p.token.get('again', [])} & set(allowed) - {f['value']}
        f['why'] = ['reads_differ'] if votes else []
    return f


def guess_unit(f, allowed):
    """单位没读出来，而这个项目只有一种常用单位：先填上，但一定要人看。"""
    if len(allowed) == 1:
        f['value'] = next(iter(allowed))
        f['why'] = ['unit_guess']
    return f


def ref_field(cell):
    ps = [p for p in cell if p.kind in ('range', 'bound')]
    if not ps:
        f = blank()
        f.update(low=None, high=None)
        return f
    p = ps[0]
    norm = lambda s: (lambda r: r and (parse.number(r[0]), parse.number(r[1])))(parse.ref_range(s))
    f = base_field(p, 'ref', norm)
    low, high, sure = parse.ref_range(p.text)
    f.update(low=low, high=high, value=p.text)
    if not sure:
        f['why'].append('range_bad')
    pen_marks(f, p)
    if 'uneven' in f['why']:
        f['why'].remove('uneven')
    return f


def item_field(row, unit):
    ps = row.get('name', []) + row.get('abbr', [])
    ps = [p for p in ps if p.kind in ('text', 'unit') and p.text]
    if not ps:
        f = blank()
        f['why'] = ['name_unknown']
        return f, None
    code, sure, how = names.resolve([p.text for p in ps], unit)
    xs = [q for p in ps for q in p.box]
    x0, y0, x1, y1 = min(q[0] for q in xs), min(q[1] for q in xs), max(q[0] for q in xs), max(q[1] for q in xs)
    f = {'text': ' '.join(p.text for p in ps), 'value': code, 'box': [[round(x0, 1), round(y0, 1)], [round(x1, 1), round(y0, 1)], [round(x1, 1), round(y1, 1)], [round(x0, 1), round(y1, 1)]],
         'score': min(p.token['score'] for p in ps), 'why': []}
    if not sure:
        f['why'].append({'close': 'name_close', 'conflict': 'name_conflict', 'unknown': 'name_unknown'}[how])
    elif f['score'] < SCORE_MIN['item'] and len(ps) == 1:
        f['why'].append('low_score')
    return f, code


def find_dates(tokens):
    """采样时间、报告时间。日期和时分常被认成两段，把同一行右边紧挨着的一段也接上再认。"""
    out = {}
    lines = extract.to_lines([extract.Piece('text', t['text'], t) for t in tokens])

    def after_label(text, words):
        spots = [text.find(w) for w in words if w in text]
        return text[min(spots):] if spots else None

    for role, words in ((role, [w]) for role, ws in DATE_WORDS.items() for w in ws):
        for line in lines:
            for i, p in enumerate(line):
                text = after_label(p.text, words)
                if role in out or text is None:
                    continue
                parts = [p]
                nxt = line[i + 1] if i + 1 < len(line) else None
                if nxt and re.match(r'\s*\d', nxt.text) and not any(w in nxt.text for ws in DATE_WORDS.values() for w in ws) and (parse.date(text) or ('',))[0].count(':') == 0:
                    parts.append(nxt)

                def joined(k):
                    """第 k 遍读数拼起来（0 是第一遍）。"""
                    ts = [q.token['text'] if k == 0 else (q.token.get('again') or [[q.token['text']]] * 2)[k - 1][0] for q in parts]
                    ts[0] = after_label(ts[0], words) or ts[0]
                    return ' '.join(ts)

                got = parse.date(joined(0))
                if not got:
                    continue
                again = [parse.date(joined(k)) for k in (1, 2)]
                src = parts[-1] if not parse.date(text) else p
                f = {'text': joined(0), 'value': got[0], 'box': src.token['box'], 'score': min(q.token['score'] for q in parts), 'why': []}
                if f['score'] < SCORE_MIN['date'] or not got[1]:
                    f['why'].append('low_score')
                if any(a is None or a[0] != got[0] for a in again):
                    f['why'].append('reads_differ')
                if any(q.token.get('color', 0) > .005 for q in parts):
                    f['why'].append('ink')
                out[role] = f
    for role in DATE_WORDS:
        out.setdefault(role, {'text': '', 'value': None, 'box': None, 'score': 0.0, 'why': []})
    if out['sampled']['value'] and out['reported']['value'] and len(out['sampled']['value']) != len(out['reported']['value']):
        min(out.values(), key=lambda f: len(f['value']))['why'].append('date_partial')
    return out


UNREADABLE = .35       # 认得勉强的字占到这么多，就整张拒读
TOO_MANY_LOOKS = .4    # 要人看的格子超过四成，也整张拒读：逐格核对比重拍一张还慢，剩下没标的也不敢信


def unclear_share(tokens):
    """认得很勉强的字占多少。"""
    scores = [t['score'] for t in tokens if len(t['text'].strip()) >= 2]
    return round(sum(x < .8 for x in scores) / len(scores), 3) if scores else 1.0


def build(evidence, today=None, use_arithmetic=True, use_second_read=True):
    """证据变成录入单。纯文字逻辑，不碰图片，不调大模型。

    照片糊到大半认不清、或者四成以上的格子都要人看时，整张拒读，一个数也不给。
    """
    today = today or datetime.date.today()
    # 糊的照片上笔画会连成一片，量出来的"划线""粗细"不作数
    ignore = ({'again'} if not use_second_read else set()) | ({'strike', 'thick'} if evidence.get('sharpness', 1e9) < 100 else set())
    tokens = [{k: v for k, v in t.items() if k not in ignore} for t in evidence['tokens']] if ignore else evidence['tokens']
    raw, header_found, gaps = extract.table_rows(tokens)
    rows = []
    for n, r in enumerate(raw, 1):
        unit_guess = next((parse.unit(p.text)[0] for p in r.get('unit', []) if p.kind == 'unit'), None)
        item, code = item_field(r, unit_guess)
        unit = unit_field(r.get('unit', []), code)
        if code is None and unit['value'] and unit_guess != unit['value']:
            item, code = item_field(r, unit['value'])
        result, ref = result_field(r.get('result', [])), ref_field(r.get('ref', []))
        first = next((p for p in r.get('result', []) if p.kind in ('number', 'bound')), None)
        if first:
            arrow_read_as_one(first, result, ref)
        mark = ''.join(sorted({parse.ARROWS.get(p.text, '?') for p in r.get('flag', []) + [q for q in r.get('result', []) if q.kind == 'arrow']})) or '?' * ('tail_arrow' in result['why'])
        row = {'id': f'r{n}', 'block': r['block'], 'y': round(r['y'], 1), 'code': code, 'flag': mark if mark in ('H', 'L') else '?' if mark else '',
               'fields': {'item': item, 'result': result, 'unit': unit, 'ref': ref}}
        if not header_found:
            row['fields']['result']['why'].append('extra_text')
        rows.append(row)
    span = [r['y'] for r in rows]
    who = privacy.find(tokens, (min(span), max(span)) if span else None)
    out = {'rows': rows, 'dates': find_dates(tokens), 'patient': who['patient'], 'pii': who['pii'], 'gaps': gaps, 'header_found': header_found,
           'prints_arrows': any(r['flag'] for r in rows), 'unclear': unclear_share(tokens), 'refused': False}
    if out['unclear'] > UNREADABLE:
        return refuse(out)
    checks.check_all(out, today, use_arithmetic)
    every = [f for r in rows for f in r['fields'].values()]
    for f in every:
        f['why'] = list(dict.fromkeys(f['why']))
    if len(rows) >= 5 and sum(bool(f['why']) for f in every) > TOO_MANY_LOOKS * len(every):
        return refuse(out)
    return out


def refuse(out):
    """整张拒读：一个数也不给。半对半错的表比没有更危险。"""
    nothing = {role: {'text': '', 'value': None, 'box': None, 'score': 0.0, 'why': ['date_missing']} for role in DATE_WORDS}
    return {**out, 'rows': [], 'gaps': [], 'dates': nothing, 'refused': True}


def needs_look(field):
    return bool(field['why'])


def confidence(field):
    """给人看的把握程度：高、中、低。"""
    return '低' if field['value'] is None or field['score'] < .7 else '中' if field['why'] else '高'


def in_reading_order(report):
    """护士先看哪几行：没把握的、不合理的排最前，其次偏高偏低，最后其余；同一档按单子上的先后。"""
    def rank(r):
        looks = sum(needs_look(f) for f in r['fields'].values())
        hard = any(w in r['fields']['result']['why'] for w in ('impossible', 'sum', 'arrow_mismatch', 'tail_arrow', 'strike', 'ink', 'two_numbers', 'decimal', 'missing'))
        return (0 if hard else 1 if looks else 2 if r.get('level') in ('H', 'L') else 3)
    return sorted(report['rows'], key=rank)
