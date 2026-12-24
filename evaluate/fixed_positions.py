"""对照一：OCR 加固定位置。

每种见过的版式，事先在一张清楚的调试单子上量好每一列的左右边界（占页宽的几分之几），识别出的文字落在哪一列就当哪个字段。
没见过的版式没有量过的边界，用最常见的单栏版式（A）去套。识别分低于 0.9 或者格子是空的，算提醒。
它用的是同一张校正过的图、同一批识别文字、同一张项目词表，差别只在怎么分列、怎么检查。

    python -m evaluate.fixed_positions measure     在调试卷上量边界
    python -m evaluate.fixed_positions exam2       打分
"""
import json
import pathlib
import re
import sys
from statistics import median

import numpy as np

from evaluate import score
from evaluate.run import load_evidence, same_sheets, split_scores
from intake import extract, imaging, names, parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / 'evaluate/templates.json'
LOW = .9


def measure():
    """每种版式取调试卷里第一、二张清楚的，量出每一列内容的左右边界。"""
    layouts = {l['id']: l for l in json.loads((ROOT / 'synth/layouts.json').read_text(encoding='utf-8'))}
    out = {}
    for lid, spec in layouts.items():
        sheets = [(n, t) for n, t in score.truth('dev').items() if t['layout'] == lid and t['condition'] == '清楚']
        cols = {}
        for n, t in sheets:
            ev = load_evidence('dev', n, t['sha256'])
            half = -(-len(t['rows']) // spec['blocks'])
            for i, r in enumerate(t['rows']):
                for f, box in r['boxes'].items():
                    f = 'item' if f == 'abbr' else f
                    if f == 'flag':
                        continue
                    x = imaging.move_points(box, ev['H'])[:, 0] / ev['size'][0]
                    k = (i // half, f if not (f == 'item' and 'abbr' in r['boxes'] and box is r['boxes']['abbr']) else 'abbr')
                    lo, hi = cols.get(k, (9, -9))
                    cols[k] = (min(lo, float(x.min())), max(hi, float(x.max())))
        blocks = []
        for b in range(spec['blocks']):
            mine = sorted(((f, *v) for (bb, f), v in cols.items() if bb == b), key=lambda c: c[1])
            if spec.get('two_line'):
                mine = [c for c in mine if c[0] != 'item']
            edges = [mine[0][1] - .02] + [(p[2] + q[1]) / 2 for p, q in zip(mine, mine[1:])] + [mine[-1][2] + .02]
            blocks.append([[c[0], round(edges[i], 4), round(edges[i + 1], 4)] for i, c in enumerate(mine)])
        out[lid] = {'two_line': bool(spec.get('two_line')), 'blocks': blocks}
    TEMPLATES.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    return out


def field(tokens, make):
    """一格里的文字变成字段。make 把文字变成 {'value': ...} 或 None。"""
    text = ''.join(t['text'] for t in tokens)
    got = make(text) if text else None
    f = {'text': text, 'why': [], 'box': tokens[0]['box'] if tokens else None, 'value': None}
    if got:
        f.update(got)
    if not tokens:
        f['why'].append('empty')
    elif min(t['score'] for t in tokens) < LOW:
        f['why'].append('low_score')
    return f


def as_result(text):
    v = parse.value(re.sub(r'[↑↓←→]|(?<=\d)[HL]$', '', parse.clean(text)))
    return v and {'op': v[0], 'value': v[1]}


def as_unit(text):
    u = parse.unit(text)[0]
    return u and u != '10^?/L' and {'value': u}


def as_ref(text):
    r = parse.ref_range(text)
    return r and {'value': text, 'low': r[0], 'high': r[1]}


def as_item(unit):
    """同名的项目（红细胞分布宽度有两种）也用单位分辨，和正式做法一样。"""
    return lambda text: {'value': names.resolve([text], unit)[0]}


def read(ev, template):
    w = ev['size'][0]
    rows = []
    items = [(t, sum(p[0] for p in t['box']) / 4 / w, sum(p[1] for p in t['box']) / 4) for t in ev['tokens']]
    pieces = {id(t): extract.Piece('text', t['text'], t) for t in ev['tokens']}
    for b, cols in enumerate(template['blocks']):
        inside = [(t, x, y) for t, x, y in items if cols[0][1] <= x < cols[-1][2]]
        lines = extract.to_lines([pieces[id(t)] for t, _, _ in inside])
        above = None
        for line in lines:
            cell = {c[0]: [p.token for p in line if c[1] <= p.cx / w < c[2]] for c in cols}
            if template['two_line']:
                if not any(re.search(r'\d', t['text']) for t in cell.get('ref', []) + cell.get('unit', [])):
                    above = [p.token for p in line]
                    continue
                cell['item'], above = above or [], None
            # 至少两格有字、其中有数，就当一行；空着的格子会被标出来
            filled = sum(bool(cell.get(c)) for c in ('item', 'result', 'unit', 'ref'))
            has_number = any(re.search(r'\d', t['text']) for c in ('result', 'ref') for t in cell.get(c, []))
            words = parse.clean(''.join(t['text'] for t in cell.get('item', []) + cell.get('result', [])))
            if filled < 2 or not has_number or extract.FOOT.search(words) or re.search('姓名|年龄|门诊|病历|证件|住院|卡号|电话|手机|时间|日期', words):
                continue
            unit = field(cell.get('unit', []), as_unit)
            name = field(cell.get('item', []), as_item(unit['value']))
            if name['value'] is None and cell.get('abbr'):
                name = field(cell['abbr'], as_item(unit['value']))
            rows.append({'block': b, 'y': median(p.cy for p in line), 'fields': {
                'item': name, 'result': field(cell.get('result', []), as_result), 'unit': unit, 'ref': field(cell.get('ref', []), as_ref)}})
            for f in rows[-1]['fields'].values():
                if f['value'] is None and not f['why']:
                    f['why'].append('empty')     # 有字但读不成数，也当空格提醒
    from intake.report import find_dates
    dates = find_dates([{k: v for k, v in t.items() if k != 'again'} for t in ev['tokens']])
    for d in dates.values():
        d['why'] = ['empty'] if d['value'] is None else ['low_score'] if d['score'] < LOW else []
    return {'rows': rows, 'dates': dates, 'gaps': []}


def main(split):
    templates = json.loads(TEMPLATES.read_text(encoding='utf-8'))
    truth = {n: t for n, t in score.truth(split).items() if load_evidence(split, n, t['sha256'])}
    out = []
    for n, t in truth.items():
        ev = load_evidence(split, n)
        out += score.score_sheet(n, t, read(ev, templates.get(t['layout'], templates['A'])), ev['H'])
    result = {'all': score.summary(out, list(truth)), 'groups': split_scores(truth, out)}
    if split == 'exam2':
        result['same_sheets'] = same_sheets(split, truth, out)
        ours = [json.loads(line) for line in (ROOT / 'results/outcomes_exam2.jsonl').read_text(encoding='utf-8').splitlines()]
        refused = {o['image'] for o in ours if o['why'] == ['拒读']}   # 本项目整张拒读的单子，它照样给数：错里有多少出在这几张上
        result['on_sheets_we_refused'] = {'sheets': len(refused), 'silent_errors': sum(o['image'] in refused and not o['ok'] and not o['look'] for o in out)}
    (ROOT / f'results/baseline_fixed_{split}.json').write_text(json.dumps(result, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    (ROOT / f'results/outcomes_{split}_fixed.jsonl').write_text(''.join(json.dumps(o, ensure_ascii=False) + '\n' for o in out), encoding='utf-8', newline='\n')
    return result, out


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1] == 'measure':
        print(json.dumps(measure(), ensure_ascii=False))
    else:
        r, out = main(sys.argv[1])
        for k, v in {'全部': r['all'], **r['groups']}.items():
            print(k, v['sheets'], '张 悄悄读错', v['silent_errors'], '读对', f"{v['read_right']['value']:.1%}", '要人看', f"{v['need_look']['value']:.1%}")
        if '-v' in sys.argv:
            for o in out:
                if not o['ok'] and not o['look']:
                    print(o)
