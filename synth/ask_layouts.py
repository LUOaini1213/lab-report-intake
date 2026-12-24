"""请另一个本机模型（gemma3:4b）给考试卷设计两种没见过的版式。

它没见过本仓的识别规则和代码，只知道要"像一张真的化验单"。它定：表头用词、列的先后、姓名和时间的字头、
高低怎么标、范围怎么写、每个项目叫什么。纸张和字体从调试卷没用过的里面选。
它的原话存在 data/test_layouts/raw.json；人只核对"叫法对不对"，改动记在 data/test_layouts/review.json。

    python -m synth.ask_layouts ask      问（要开着 Ollama；识别程序冻结之后才跑）
    python -m synth.ask_layouts again    版式重问一次（为什么重问，见 again 的说明）
    python -m synth.ask_layouts build    按核对过的结果拼成 data/test_layouts/layouts.json
"""
import json
import pathlib
import sys

import httpx
import numpy as np

from .values import BIO, CBC

ROOT = pathlib.Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'data/test_layouts'
MODEL = 'gemma3:4b'
KEYS = ['seq', 'name', 'abbr', 'result', 'flag', 'unit', 'ref']
MEANING = '序号 seq、项目名 name、英文缩写 abbr、结果 result、高低提示 flag、单位 unit、参考范围 ref'
STYLE = """你在帮忙做一批假的化验单，用来测试软件。请设计{which}医院化验单的版式，要像真的，但和最常见的写法有些不同。
这家医院的特点：{hint}
要定下来的有：
1. 表格各列的先后和表头用词。可用的列：{meaning}。至少要有项目名、结果、单位、参考范围，其余可有可无，先后你来定。
2. 病人信息和时间的字头用词（姓名、性别、年龄、编号、电话、采样时间、报告时间）。
3. 高低怎么标：arrow 是箭头单独一列，HL 是 H/L 单独一列，word 是"偏高/偏低"单独一列，gaodi 是"高/低"单独一列；没有 flag 这一列时，用 arrow_after 或 HL_after 跟在结果后面。
4. 参考范围怎么写，用 {{lo}} 和 {{hi}} 代表下限和上限。"""
NAMES = """下面是化验项目的缩写和标准中文名。请写出{which}医院化验单上这些项目的中文叫法。
要求：是医院里真的有人这么印的叫法，意思完全一样；可以和标准名相同，也可以是常见的别名；不要解释，不要加括号。
{items}"""
HINTS = {'F': '县里的医院，单子是几年前的老系统打的，喜欢用老叫法', 'G': '一家新开的私立医院，单子想让病人看得懂'}


def text():
    return {'type': 'string'}


STYLE_SCHEMA = {
    'type': 'object',
    'required': ['title', 'columns', 'labels', 'flag', 'unit_style', 'ref_style', 'upper_only', 'lower_only', 'date_style', 'dates_at', 'lines'],
    'properties': {
        'title': text(),
        'columns': {'type': 'array', 'minItems': 4, 'maxItems': 7, 'items': {'type': 'object', 'required': ['key', 'header'], 'properties': {'key': {'type': 'string', 'enum': KEYS}, 'header': text()}}},
        'labels': {'type': 'object', 'required': ['name', 'sex', 'age', 'id', 'phone', 'sampled', 'reported'], 'properties': {k: text() for k in ('name', 'sex', 'age', 'id', 'phone', 'sampled', 'reported')}},
        'flag': {'type': 'string', 'enum': ['arrow', 'HL', 'word', 'gaodi', 'arrow_after', 'HL_after']},
        'unit_style': {'type': 'string', 'enum': ['sup', 'caret', 'star', 'x_caret']},
        'ref_style': text(), 'upper_only': text(), 'lower_only': text(),
        'date_style': {'type': 'string', 'enum': ['2026-01-02 03:04', '2026/01/02 03:04', '2026年01月02日 03:04', '2026.01.02 03:04']},
        'dates_at': {'type': 'string', 'enum': ['top', 'bottom']},
        'lines': {'type': 'string', 'enum': ['three', 'grid', 'none']},
    }}


def chat(prompt, schema, seed):
    r = httpx.post('http://127.0.0.1:11434/api/chat', timeout=300, json={
        'model': MODEL, 'stream': False, 'format': schema, 'options': {'temperature': .8, 'seed': seed, 'num_ctx': 4096, 'num_predict': 1800}, 'messages': [{'role': 'user', 'content': prompt}]})
    r.raise_for_status()
    return json.loads(r.json()['message']['content'])


def ask():
    if (FOLDER / 'raw.json').exists():
        raise SystemExit('已经问过了。出题只出一次，不挑。')
    items = {i['code']: i for i in json.loads((ROOT / 'intake/items.json').read_text(encoding='utf-8'))}
    raw = {'model': MODEL}
    for n, lid in enumerate(('F', 'G')):
        which = '第一家' if n == 0 else '第二家'
        style = chat(STYLE.format(which=which, hint=HINTS[lid], meaning=MEANING), STYLE_SCHEMA, 100 + n)
        words = {}
        for group in (CBC, BIO):
            listing = '\n'.join(f"{c}: {items[c]['zh']}" for c in group)
            schema = {'type': 'object', 'required': group, 'properties': {c: text() for c in group}}
            words.update(chat(NAMES.format(which=which, items=listing), schema, 200 + n))
        raw[lid] = {'hint': HINTS[lid], 'style': style, 'words': words}
        print(lid, json.dumps(style, ensure_ascii=False))
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / 'raw.json').write_text(json.dumps(raw, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')


AGAIN = """你在帮忙做一批假的化验单，用来测试软件。请给{which}医院的化验单定用词和写法：像真的，但和最常见的写法不一样。
这家医院的特点：{hint}
1. headers：表格从左到右的列已经排好：{order}。请给每一列写表头用词，用医院里真的见得到、但不是最常见的说法。
2. labels：单子上印在内容前面的字头，不是内容本身。例如姓名前面印的是"姓名"，不是某个人的名字；采样时间前面印的是"采样时间"，不是一个日期。
3. flag：偏高偏低怎么标。{flags}
4. ref_style：参考范围怎么印，必须同时含 {{lo}} 和 {{hi}}，例如 {{lo}}~{{hi}}。upper_only：只有上限时怎么印，必须含 {{hi}}。lower_only：只有下限时怎么印，必须含 {{lo}}。"""
WITH_FLAG = '选一种：arrow（↑↓）、HL（H/L）、word（偏高/偏低）、gaodi（高/低）。'
NO_FLAG = '没有单独的提示列，选 arrow_after（↑↓跟在结果后面）或 HL_after（H/L 跟在结果后面）。'
KEY_NAME = dict(seq='序号', name='项目名', abbr='英文缩写', result='结果', flag='高低提示', unit='单位', ref='参考范围')


def known_orders():
    specs = json.loads((ROOT / 'synth/layouts.json').read_text(encoding='utf-8'))
    return {tuple(c[0] for c in s['columns']) for s in specs} | {('seq', 'name', 'abbr', 'result', 'unit', 'ref')}


def draw_order(rng, taken):
    """列的先后由随机数定：序号要有就在最左，项目名在结果前面，不能和已有的版式一样。"""
    while True:
        keys = ['name', 'result', 'unit', 'ref'] + [k for k, p in (('abbr', .5), ('flag', .6)) if rng.random() < p]
        keys = [keys[i] for i in rng.permutation(len(keys))]
        if rng.random() < .5:
            keys = ['seq'] + keys
        plain = lambda o: tuple(k for k in o if k not in ('flag', 'seq'))
        if keys.index('name') < keys.index('result') and plain(keys) not in {plain(o) for o in taken}:
            return keys


def faults(style, keys):
    """一份回答合不合格，全由程序判断，不看识别程序读不读得出来。"""
    out = []
    heads = [style['headers'][k] for k in keys]
    if len(set(heads)) < len(heads) or any(not 1 <= len(h.strip()) <= 8 or any(ch.isdigit() for ch in h) for h in heads):
        out.append('表头有重复或者不像表头')
    labels = list(style['labels'].values())
    if len(set(labels)) < len(labels) or any(any(ch.isdigit() for ch in v) or not 2 <= len(v.strip('：: ')) <= 8 for v in labels):
        out.append('字头填成了内容，或者有重复')
    if '{lo}' not in style['ref_style'] or '{hi}' not in style['ref_style'] or '{hi}' not in style['upper_only'] or '{lo}' not in style['lower_only']:
        out.append('参考范围的写法里少了 {lo} 或 {hi}')
    if ('flag' in keys) == style['flag'].endswith('_after'):
        out.append('高低提示的写法和有没有这一列对不上')
    return out


def again():
    """第一次的回答把字头填成了示例值，两家又几乎一样、和调试卷的 A 版式雷同，等于没出新题；
    再问六次，它排出来的列都是同一个最常见的先后。那时一张考试图都还没画。
    所以改成：列的先后由随机数定，用词和写法由它定；按种子一个个试，取第一份合格的，每次的原话都留着。"""
    raw = json.loads((FOLDER / 'raw.json').read_text(encoding='utf-8'))
    taken = known_orders()
    rng = np.random.default_rng(20261224)
    for n, lid in enumerate(('F', 'G')):
        if 'style_first' in raw[lid]:
            raise SystemExit('已经重问过了')
        keys = draw_order(rng, taken)
        taken.add(tuple(keys))
        raw[lid]['style_first'], raw[lid]['order'], raw[lid]['tries'] = raw[lid].pop('style'), keys, []
        schema = json.loads(json.dumps(STYLE_SCHEMA))
        schema['properties'].pop('columns')
        schema['properties']['headers'] = {'type': 'object', 'required': keys, 'properties': {k: text() for k in keys}}
        schema['required'] = ['headers' if r == 'columns' else r for r in schema['required']]
        ask_for = AGAIN.format(which='第一家' if n == 0 else '第二家', hint=HINTS[lid], order='、'.join(f'{KEY_NAME[k]}（{k}）' for k in keys), flags=WITH_FLAG if 'flag' in keys else NO_FLAG)
        for seed in range(300 + 50 * n, 330 + 50 * n):
            style = chat(ask_for, schema, seed)
            bad = faults(style, keys)
            raw[lid]['tries'].append({'seed': seed, 'faults': bad, 'style': style})
            print(lid, seed, bad or '合格', json.dumps(style, ensure_ascii=False), flush=True)
            if not bad:
                raw[lid]['style'] = {**style, 'columns': [{'key': k, 'header': style['headers'][k].strip()} for k in keys]}
                break
        else:
            raise SystemExit(f'{lid} 试了 30 次都不合格')
    (FOLDER / 'raw.json').write_text(json.dumps(raw, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')


WIDTH = {'seq': .07, 'name': .30, 'abbr': .13, 'result': .13, 'flag': .09, 'unit': .14, 'ref': .19}
PAPER = {'F': {'page': [1240, 1754], 'body_font': 'fang', 'title_font': 'kai', 'size': 24, 'row_h': 46, 'margin': 75, 'hospital': '仿真县虚构第二人民医院'},
         'G': {'page': [1240, 1754], 'body_font': 'notosans', 'title_font': 'notoserif', 'size': 22, 'row_h': 47, 'margin': 85, 'hospital': '假想城虚构仁和医院'}}
DATE = {'2026-01-02 03:04': '%Y-%m-%d %H:%M', '2026/01/02 03:04': '%Y/%m/%d %H:%M', '2026年01月02日 03:04': '%Y年%m月%d日 %H:%M', '2026.01.02 03:04': '%Y.%m.%d %H:%M'}


def build():
    raw = json.loads((FOLDER / 'raw.json').read_text(encoding='utf-8'))
    review = json.loads((FOLDER / 'review.json').read_text(encoding='utf-8'))
    out = []
    for lid in ('F', 'G'):
        style, fix = raw[lid]['style'], review[lid]
        style = {**style, **fix.get('style', {})}
        words = {**raw[lid]['words'], **{c: v['used'] for c, v in fix['words'].items()}}
        cols, seen = [], set()
        for c in style['columns']:
            if c['key'] not in seen:
                seen.add(c['key'])
                cols.append([c['key'], c['header'], WIDTH[c['key']]])
        total = sum(c[2] for c in cols)
        cols = [[k, h, round(w / total, 4)] for k, h, w in cols]
        lab = {k: v.rstrip('：: ') + '：' for k, v in style['labels'].items()}
        out.append({'id': lid, 'name': raw[lid]['hint'], **PAPER[lid], 'blocks': 1, 'lines': style['lines'], 'title': '{hospital}' + style['title'], 'result_align': 'left',
                    'info': [[['name', lab['name']], ['sex', lab['sex']], ['age', lab['age']]], [['id', lab['id']], ['phone', lab['phone']]]],
                    'columns': cols, 'flag': style['flag'], 'unit_style': style['unit_style'], 'ref_style': style['ref_style'], 'upper_only': style['upper_only'], 'lower_only': style['lower_only'],
                    'name_style': '{zh}', 'words': words, 'dates': [['sampled', lab['sampled']], ['reported', lab['reported']]], 'date_fmt': DATE[style['date_style']], 'dates_at': style['dates_at'],
                    'foot': ['检验者：检验员丁', '核对者：审核员戊'], 'name_again': 'footer' if lid == 'G' else None})
    (FOLDER / 'layouts.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    print('写了', len(out), '种版式')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    {'ask': ask, 'again': again, 'build': build}[sys.argv[1]]()
