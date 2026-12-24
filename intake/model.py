"""规则拿不准的行，问一下本机的大模型（Ollama，qwen3.5:4b）。

它只做一件事：看这一行已经识别出来的文字，说出这是词表里的哪一项，并把结果、单位、参考范围原样抄出来。
- 送出去之前先遮住个人信息，而且只送表格里的这一行，表头那几行（姓名、证件号）从来不送。
- 它抄的每个值都要能在这行文字里完整找到，找不到就扔掉。
- 它填的字段一律标"要人看"。
"""
import json
import os
import re

import httpx

from . import names, parse, privacy

URL = os.environ.get('INTAKE_OLLAMA', 'http://127.0.0.1:11434')
MODEL = os.environ.get('INTAKE_MODEL', 'qwen3.5:4b')
ASK = """下面是一张化验单里的一行，由文字识别得到，可能有错字。
请判断它是词表里的哪一个项目，并从这行文字里原样抄出结果、单位、参考范围。
规则：只能抄这行里有的字，不改写，不补全；找不到的填空字符串；词表里没有合适的项目就填 NONE。

这一行：{line}

词表（代号 中文名）：
{items}"""


def wants_help(row):
    """哪些行要问：项目名没认准，或者结果、参考范围没读到但这行还有没用上的文字。"""
    why = row['fields']['item']['why']
    return any(w in why for w in ('name_unknown', 'name_close', 'name_conflict')) and bool(row['fields']['item']['text'])


def row_text(row, pii):
    """这一行送给模型的文字，已遮住个人信息。"""
    parts = [row['fields'][k]['text'] for k in ('item', 'result', 'unit', 'ref')]
    return ' | '.join(privacy.scrub(p, pii) for p in parts if p)


def prompt(row, pii, codes):
    items = '\n'.join(f"{c} {names.BY_CODE[c]['zh']}" for c in codes)
    return ASK.format(line=row_text(row, pii), items=items)


def schema(codes):
    text = {'type': 'string'}
    return {'type': 'object', 'required': ['item', 'result', 'unit', 'ref'],
            'properties': {'item': {'type': 'string', 'enum': [*codes, 'NONE']}, 'result': text, 'unit': text, 'ref': text}}


def ask(row, pii, codes, client=None, timeout=180):
    """返回模型的回答（dict）。模型没开、超时、答非所问都返回 None，流程照常走人工。"""
    body = {'model': MODEL, 'stream': False, 'think': False, 'format': schema(codes), 'options': {'temperature': 0, 'num_ctx': 4096, 'num_predict': 200},
            'messages': [{'role': 'user', 'content': prompt(row, pii, codes)}]}
    try:
        r = (client or httpx).post(URL + '/api/chat', json=body, timeout=timeout)
        r.raise_for_status()
        return json.loads(r.json()['message']['content'])
    except (httpx.HTTPError, ValueError, KeyError):
        return None


def really_there(value, line):
    """模型给的值在这行文字里是不是完整出现：前后不能还连着别的数字，免得把 22.5 抄成 2.5 也算找到。"""
    v, s = parse.clean(value), parse.clean(line)
    if not v:
        return False
    for m in re.finditer(re.escape(v), s):
        before, after = s[:m.start()][-1:], s[m.end():][:1]
        if (v[0].isdigit() and (before.isdigit() or before == '.')) or (v[-1].isdigit() and (after.isdigit() or after == '.')):
            continue
        return True
    return False


def codes_for(report):
    """给模型看的词表：按这张单子上已经认出来的项目猜是血常规还是生化，只给那一半。"""
    order = [i['code'] for i in names.ITEMS]
    cut = order.index('ALT')
    seen = [r['code'] for r in report['rows'] if r['code']]
    cbc = sum(order.index(c) < cut for c in seen)
    if not seen:
        return order
    return order[:cut] if cbc * 2 > len(seen) else order[cut:]


def apply(row, answer):
    """把核对过的回答填进这一行。返回真正用上的字段名列表。"""
    if not answer:
        return []
    line = ' '.join(row['fields'][k]['text'] for k in ('item', 'result', 'unit', 'ref') if row['fields'][k]['text'])
    used = []
    f = row['fields']
    code = answer.get('item')
    if code in names.BY_CODE and shares_words(code, f['item']['text']):
        row['code'] = f['item']['value'] = code
        f['item']['why'] = ['model']
        used.append('item')
    if f['result']['value'] is None and really_there(answer.get('result', ''), line):
        v = parse.value(answer['result'])
        if v:
            f['result'].update(text=answer['result'], op=v[0], value=v[1], why=['model'])
            used.append('result')
    if f['ref'].get('value') is None and really_there(answer.get('ref', ''), line):
        r = parse.ref_range(answer['ref'])
        if r:
            f['ref'].update(text=answer['ref'], low=r[0], high=r[1], value=answer['ref'], why=['model'])
            used.append('ref')
    return used


def shares_words(code, text):
    """模型选的项目，和这行的名字至少要有一半的字相同（中文名或缩写都行），防止它张冠李戴。"""
    k = names.key(text)
    item = names.BY_CODE[code]
    for a in item['aliases'] + item['abbrs']:
        a = names.key(a)
        if len(a) >= 2 and sum(ch in k for ch in a) >= max(2, len(a) * .5):
            return True
    return False
