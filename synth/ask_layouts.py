"""请另一个本机模型（gemma3:4b）给每次考试出两种没见过的版式。

它没见过本仓的识别规则和代码。列的先后由随机数定；表头用词、病人信息的字头、高低怎么标、范围怎么印、每个项目叫什么，由它写。
纸张和字体从调试卷没用过的里面选。按种子一个个试，取第一份合格的（合不合格由程序判断，不看识别程序读不读得出来）。
它的原话存在 data/{exam}_layouts/raw.json；AI 助手只核对"叫法对不对"，改动和理由记在 review.json。

    python -m synth.ask_layouts exam2 ask      问（要开着 Ollama；识别程序冻结之后才跑，只问一次）
    python -m synth.ask_layouts exam2 build    按核对过的结果拼成 layouts.json

第一次考试时走过弯路：最早让它连列的先后一起定，它把字头填成了示例值，两家排得一模一样；再问六次，列的先后还是同一个。
那时一张考试图都还没画，于是改成现在的办法。最早那次的原话也留在 data/exam1_layouts/raw.json 的 style_first 里。
"""
import json
import pathlib
import sys

import httpx
import numpy as np

from .values import BIO, CBC

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODEL = 'gemma3:4b'
NAMES = """下面是化验项目的缩写和标准中文名。请写出{which}医院化验单上这些项目的中文叫法。
要求：是医院里真的有人这么印的叫法，意思完全一样；可以和标准名相同，也可以是常见的别名；不要解释，不要加括号。
{items}"""
EXAMS = {
    'exam1': {'rng': 20261224, 'seed': 300, 'F': '县里的医院，单子是几年前的老系统打的，喜欢用老叫法', 'G': '一家新开的私立医院，单子想让病人看得懂'},
    'exam2': {'rng': 20261225, 'seed': 500, 'H': '市里的大医院，检验科自己排的版，用词讲究', 'J': '乡镇卫生院，打印机旧，用词随意、能省就省'},
}
PAPER = {'F': {'page': [1240, 1754], 'body_font': 'fang', 'title_font': 'kai', 'size': 24, 'row_h': 46, 'margin': 75, 'hospital': '仿真县虚构第二人民医院'},
         'G': {'page': [1240, 1754], 'body_font': 'notosans', 'title_font': 'notoserif', 'size': 22, 'row_h': 47, 'margin': 85, 'hospital': '假想城虚构仁和医院'},
         'H': {'page': [1240, 1754], 'body_font': 'notoserif', 'title_font': 'hei', 'size': 21, 'row_h': 45, 'margin': 65, 'hospital': '样板市虚构中心医院'},
         'J': {'page': [1240, 1754], 'body_font': 'kai', 'title_font': 'fang', 'size': 25, 'row_h': 47, 'margin': 90, 'hospital': '试验镇虚构卫生院'}}
NAME_AGAIN = {'G': 'footer', 'H': 'barcode'}


def text():
    return {'type': 'string'}


STYLE_SCHEMA = {
    'type': 'object',
    'required': ['title', 'headers', 'labels', 'flag', 'unit_style', 'ref_style', 'upper_only', 'lower_only', 'date_style', 'dates_at', 'lines'],
    'properties': {
        'title': text(),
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


def ask(exam):
    folder, cfg = ROOT / 'data' / f'{exam}_layouts', EXAMS[exam]
    if (folder / 'raw.json').exists():
        raise SystemExit('已经问过了。出题只出一次，不挑。')
    items = {i['code']: i for i in json.loads((ROOT / 'intake/items.json').read_text(encoding='utf-8'))}
    taken = known_orders()
    for f in sorted((ROOT / 'data').glob('exam*_layouts/layouts.json')):
        taken |= {tuple(c[0] for c in spec['columns']) for spec in json.loads(f.read_text(encoding='utf-8'))}
    raw, rng = {'model': MODEL}, np.random.default_rng(cfg['rng'])
    for n, lid in enumerate(k for k in cfg if len(k) == 1):
        which = ['第一家', '第二家'][n]
        keys = draw_order(rng, taken)
        taken.add(tuple(keys))
        raw[lid] = {'hint': cfg[lid], 'order': keys, 'tries': []}
        schema = json.loads(json.dumps(STYLE_SCHEMA))
        schema['properties']['headers'] = {'type': 'object', 'required': keys, 'properties': {k: text() for k in keys}}
        question = AGAIN.format(which=which, hint=cfg[lid], order='、'.join(f'{KEY_NAME[k]}（{k}）' for k in keys), flags=WITH_FLAG if 'flag' in keys else NO_FLAG)
        for seed in range(cfg['seed'] + 50 * n, cfg['seed'] + 50 * n + 30):
            style = chat(question, schema, seed)
            bad = faults(style, keys)
            raw[lid]['tries'].append({'seed': seed, 'faults': bad, 'style': style})
            print(lid, seed, bad or '合格', json.dumps(style, ensure_ascii=False), flush=True)
            if not bad:
                raw[lid]['style'] = {**style, 'columns': [{'key': k, 'header': style['headers'][k].strip()} for k in keys]}
                break
        else:
            raise SystemExit(f'{lid} 试了 30 次都不合格')
        words = {}
        for group in (CBC, BIO):
            listing = '\n'.join(f"{c}: {items[c]['zh']}" for c in group)
            words.update(chat(NAMES.format(which=which, items=listing), {'type': 'object', 'required': group, 'properties': {c: text() for c in group}}, cfg['seed'] - 100 + n))
        raw[lid]['words'] = words
        print(lid, json.dumps(words, ensure_ascii=False), flush=True)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'raw.json').write_text(json.dumps(raw, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')


WIDTH = {'seq': .07, 'name': .30, 'abbr': .13, 'result': .13, 'flag': .09, 'unit': .14, 'ref': .19}
DATE = {'2026-01-02 03:04': '%Y-%m-%d %H:%M', '2026/01/02 03:04': '%Y/%m/%d %H:%M', '2026年01月02日 03:04': '%Y年%m月%d日 %H:%M', '2026.01.02 03:04': '%Y.%m.%d %H:%M'}


def build(exam):
    folder = ROOT / 'data' / f'{exam}_layouts'
    raw, review = (json.loads((folder / f).read_text(encoding='utf-8')) for f in ('raw.json', 'review.json'))
    out = []
    for lid in (k for k in EXAMS[exam] if len(k) == 1):
        style = {**raw[lid]['style'], **review[lid].get('style', {})}
        words = {**raw[lid]['words'], **{c: v['used'] for c, v in review[lid]['words'].items()}}
        total = sum(WIDTH[c['key']] for c in style['columns'])
        cols = [[c['key'], c['header'], round(WIDTH[c['key']] / total, 4)] for c in style['columns']]
        lab = {k: v.rstrip('：: ') + '：' for k, v in style['labels'].items()}
        out.append({'id': lid, 'name': raw[lid]['hint'], **PAPER[lid], 'blocks': 1, 'lines': style['lines'], 'title': '{hospital}' + style['title'], 'result_align': 'left',
                    'info': [[['name', lab['name']], ['sex', lab['sex']], ['age', lab['age']]], [['id', lab['id']], ['phone', lab['phone']]]],
                    'columns': cols, 'flag': style['flag'], 'unit_style': style['unit_style'], 'ref_style': style['ref_style'], 'upper_only': style['upper_only'], 'lower_only': style['lower_only'],
                    'name_style': '{zh}', 'words': words, 'dates': [['sampled', lab['sampled']], ['reported', lab['reported']]], 'date_fmt': DATE[style['date_style']], 'dates_at': style['dates_at'],
                    'foot': ['检验者：检验员丁', '核对者：审核员戊'], 'name_again': NAME_AGAIN.get(lid)})
    (folder / 'layouts.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    print('写了', len(out), '种版式')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    {'ask': ask, 'build': build}[sys.argv[2]](sys.argv[1])
