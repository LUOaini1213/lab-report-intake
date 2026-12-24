"""对照二：只用大模型。整张图直接给 qwen3.5:4b，让它按固定格式抄出表格，看不清的写空；空的算提醒。

给它的是和正式做法同一张校正过的图（转正、拉平、去影子之前的彩图），缩到最长边 1600 点。

    python -m evaluate.model_only ask exam2 --minutes 9     分批问，存一张算一张，断了能续（要开着 Ollama）
    python -m evaluate.model_only score exam2               打分
"""
import argparse
import base64
import json
import pathlib
import sys
import time

import cv2
import httpx
import numpy as np

from evaluate import score
from evaluate.run import CONDITIONS, load_evidence, split_scores
from intake import imaging, model, names, parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
SIDE = 1600
SHEETS = 24   # 一张要两三分钟，只问均匀的 24 张（见 docs/scoring.md 的改动记录）
ASK = """这是一张化验单的照片。把表格里每一行检验项目按顺序抄下来，每行四样：项目名、结果、单位、参考范围。
规则：照抄，不改写，不计算，不补全。结果只写数字，带 < 或 > 的保留，箭头和 H、L 不要写。有人用笔改过的，写改后的数。看不清的写空字符串，不要猜。
再抄采样时间和报告时间，写成 2026-01-02 03:04 的样子。"""
TEXT = {'type': 'string'}
SCHEMA = {'type': 'object', 'required': ['rows', 'sampled', 'reported'],
          'properties': {'rows': {'type': 'array', 'maxItems': 40, 'items': {'type': 'array', 'items': TEXT, 'minItems': 4, 'maxItems': 4}}, 'sampled': TEXT, 'reported': TEXT}}


def path(split):
    return ROOT / 'results/model_only' / f'{split}.json'


def known(split):
    p = path(split)
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}


def flat_picture(split, name, ev):
    img = imaging.load((ROOT / 'data' / split / 'img' / f'{name}.jpg').read_bytes())
    w, h = ev['size']
    flat = cv2.warpPerspective(img, np.array(ev['H']), (w, h), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
    s = min(1.0, SIDE / max(w, h))
    flat = cv2.resize(flat, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else flat
    return base64.b64encode(cv2.imencode('.jpg', flat, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()).decode()


def balanced(truth):
    """提问的先后：六种拍照情况、见过和没见过的版式轮着来，中途停下也是均匀的一批。"""
    order = []
    for c in CONDITIONS:
        seen = [n for n, t in truth.items() if t['condition'] == c and t['layout'] in 'ABCDE']
        new = [n for n, t in truth.items() if t['condition'] == c and t['layout'] not in 'ABCDE']
        mixed = [n for pair in zip(seen, new) for n in pair] + seen[len(new):] + new[len(seen):]
        order += [(i, CONDITIONS.index(c), n) for i, n in enumerate(mixed)]
    return [n for _, _, n in sorted(order)]


def answered(split, truth):
    """答过的单子，按提问的先后，只取整轮的（一轮六张，六种拍照情况各一张），这样总是均匀的。"""
    have = known(split)
    names = [n for n in balanced(truth)[:SHEETS] if n in have]
    return names[:len(names) // 6 * 6] or names


def ask(split, minutes, only=None):
    t0, done = time.time(), known(split)
    truth = score.truth(split)
    for name in balanced(truth)[:SHEETS]:
        t = truth[name]
        if name in done or (only and name not in only):
            continue
        ev = load_evidence(split, name, t['sha256'])
        if ev is None:
            continue
        if time.time() - t0 > minutes * 60:
            print('到点了，剩下的下次接着问')
            break
        t1 = time.time()
        r = httpx.post(model.URL + '/api/chat', timeout=400, json={
            'model': model.MODEL, 'stream': False, 'think': False, 'format': SCHEMA, 'options': {'temperature': 0, 'num_ctx': 6144, 'num_predict': 2200},
            'messages': [{'role': 'user', 'content': ASK, 'images': [flat_picture(split, name, ev)]}]}).json()
        text = r.get('message', {}).get('content', '')
        done[name] = {'seconds': round(time.time() - t1, 1), 'tokens': r.get('eval_count'), 'finished': r.get('done_reason'), 'answer': text}
        path(split).parent.mkdir(parents=True, exist_ok=True)
        path(split).write_text('{\n' + ',\n'.join(f'{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}' for k, v in done.items()) + '\n}\n', encoding='utf-8', newline='\n')
        print(name, done[name]['seconds'], '秒', done[name]['tokens'], '词', done[name]['finished'], flush=True)
    print(len(done), '张有回答')


def as_report(text):
    """模型的回答变成和正式做法一样的结构。JSON 没写完整的，能救几行算几行。"""
    try:
        d = json.loads(text)
    except ValueError:
        cut = text.rfind(']')
        d = {'rows': []}
        while cut > 0:
            try:
                d = json.loads(text[:cut + 1] + ']}')
                break
            except ValueError:
                cut = text.rfind(']', 0, cut)
    rows = []
    for r in d.get('rows', []):
        name, result, unit, ref = [str(x or '') for x in (list(r) + [''] * 4)[:4]]
        v, u, g = parse.value(result.rstrip('↑↓HL ')), parse.unit(unit)[0], parse.ref_range(ref)
        code = names.resolve([name], u)[0]     # 同名的项目（红细胞分布宽度有两种）也用单位分辨，和正式做法一样
        f = lambda raw, value, **kw: {'text': raw, 'value': value, 'why': [] if raw.strip() and value is not None else ['empty'], **kw}
        rows.append({'fields': {'item': f(name, code), 'result': f(result, v and v[1], op=v[0] if v else ''), 'unit': f(unit, None if u == '10^?/L' else u),
                                'ref': f(ref, ref if g else None, low=g and g[0], high=g and g[1])}})
        if code and '' in names.BY_CODE[code]['units'] and not unit.strip():
            rows[-1]['fields']['unit'] = {'text': '', 'value': '', 'why': []}
    dates = {}
    for k in ('sampled', 'reported'):
        got = parse.date(d.get(k) or '')
        dates[k] = {'value': got and got[0], 'why': [] if got else ['empty']}
    return {'rows': rows, 'dates': dates, 'gaps': []}


def pair(t, report):
    """它不给位置，只能按内容配对：先按项目对上，剩下的按先后顺序对。"""
    left, taken = list(range(len(report['rows']))), {}
    for i, want in enumerate(t['rows']):
        j = next((j for j in left if report['rows'][j]['fields']['item']['value'] == want['code']), None)
        if j is not None:
            taken[i] = j
            left.remove(j)
    for i in range(len(t['rows'])):
        if i not in taken:
            before = max([taken[k] for k in taken if k < i], default=-1)
            after = min([taken[k] for k in taken if k > i], default=len(report['rows']))
            j = next((j for j in left if before < j < after), None)
            if j is not None:
                taken[i] = j
                left.remove(j)
    return [(i, report['rows'][taken[i]] if i in taken else None) for i in range(len(t['rows']))], [report['rows'][j] for j in left]


def score_sheet(name, t, report):
    out = []
    pairs, extra = pair(t, report)
    for i, row in pairs:
        want = t['rows'][i]
        for f in score.FIELDS:
            shown = {'item': want['code'], 'result': want['result'], 'unit': want['unit'], 'ref': [want['low'], want['high']]}[f]
            got = row['fields'][f] if row else None
            out.append({'image': name, 'row': i, 'field': f, 'want': shown, 'ok': bool(row and score.right(f, got, want)), 'look': bool(row and got['why']),
                        'got': got and got['text'], 'why': got['why'] if row else [], **({} if row else {'lost_row': True})})
    for r in extra:
        for f in score.FIELDS:
            g = r['fields'][f]
            if g['value'] not in (None, ''):
                out.append({'image': name, 'row': None, 'field': f, 'want': None, 'ok': False, 'look': bool(g['why']), 'got': g['text'], 'why': g['why'], 'extra': True})
    for k in ('sampled', 'reported'):
        g = report['dates'][k]
        out.append({'image': name, 'row': None, 'field': 'date_' + k, 'want': t['dates'][k], 'ok': g['value'] == t['dates'][k], 'look': bool(g['why']), 'got': g['value'], 'why': g['why']})
    return out


def main(split):
    answers, every = known(split), score.truth(split)
    truth = {n: every[n] for n in answered(split, every)}
    out = []
    for n, t in truth.items():
        out += score_sheet(n, t, as_report(answers[n]['answer']))
    secs = [answers[n]['seconds'] for n in truth]
    result = {'all': score.summary(out, list(truth)), 'groups': split_scores(truth, out), 'time': {'median': round(float(np.median(secs)), 1), 'p95': round(float(np.percentile(secs, 95)), 1)},
              'cut_short': sum(answers[n]['finished'] != 'stop' for n in truth)}
    (ROOT / f'results/baseline_model_{split}.json').write_text(json.dumps(result, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    (ROOT / f'results/outcomes_{split}_model.jsonl').write_text(''.join(json.dumps(o, ensure_ascii=False) + '\n' for o in out), encoding='utf-8', newline='\n')
    return result, out


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('do', choices=['ask', 'score'])
    ap.add_argument('split', choices=['dev', 'exam1', 'exam2'])
    ap.add_argument('--minutes', type=float, default=9)
    ap.add_argument('--only', nargs='*')
    ap.add_argument('-v', action='store_true')
    a = ap.parse_args()
    if a.do == 'ask':
        ask(a.split, a.minutes, a.only)
    else:
        r, out = main(a.split)
        for k, v in {'全部': r['all'], **r['groups']}.items():
            print(k, v['sheets'], '张 悄悄读错', v['silent_errors'], '读对', f"{v['read_right']['value']:.1%}", '要人看', f"{v['need_look']['value']:.1%}")
        print(r['time'], '没写完的', r['cut_short'])
        if a.v:
            for o in out:
                if not o['ok'] and not o['look']:
                    print(o)
