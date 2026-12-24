"""找出并遮住个人信息：姓名、证件号（门诊号、住院号等）、电话。

默认显示、送给大模型的文字、操作记录，都先过这里。
"""
import re
import unicodedata

import cv2
import numpy as np

LABEL = {
    'name': ['患者姓名', '病人姓名', '受检者姓名', '姓名', '受检者', '受检人', '就诊人', '患者', '病人'],
    'sex': ['性别'], 'age': ['年龄'],
    'id': ['门诊号', '住院号', '病历号', '就诊卡号', '就诊号', '证件号码', '证件号', '身份证号码', '身份证号', '身份证', '病案号', '登记号', '患者编号', '患者号', '健康卡号', '医保卡号', '诊疗卡号', '卡号',
           '患者ID', '病人ID', '就诊ID', '病人编号', '就诊编号', '档案号', '编号', 'ID', '医保号', '医保编号', '社保号', '社保卡号', '医疗证号', '工号', '学号', '护照号'],
    'phone': ['联系电话', '电话号码', '家庭电话', '手机号码', '手机号', '联系方式', '手机', '电话'],
}
OTHER = ['科别', '科室', '申请科室', '送检科室', '标本种类', '标本类型', '标本', '样本类型', '床号', '送检医生', '申请医生', '申请医师', '送检医师', '医生', '诊断', '病区', '样本号', '条码号',
         '采样时间', '采集时间', '采样日期', '报告时间', '报告日期', '审核时间', '接收时间', '采样', '报告', '检验者', '审核者', '复核者', '检验', '审核', '备注', '申请项目', '项目']
_ROLE = {w: r for r, ws in LABEL.items() for w in ws}
_any = lambda words: '|'.join(r'\s*'.join(w) for w in sorted(words, key=len, reverse=True))   # "姓　名"中间常隔着空
LABELS = re.compile('(' + _any([*_ROLE, *OTHER]) + r')\s*[:：]\s*')
BARE = re.compile('^(' + _any(_ROLE) + r')\s*[:：]?\s*')
_role = lambda m: _ROLE.get(re.sub(r'\s', '', m[1]))
NAME = re.compile(r'[一-鿿]{2,4}(?:·[一-鿿]{1,6})?')
NAME_SEX_AGE = re.compile(r'([一-鿿]{2,4})\s*(?:男|女)\s*\d{1,3}\s*(?:岁|Y|y)')
LONG_NUMBER = re.compile(r'\d{17}[\dXx]|(?<!\d)1\d{10}(?!\d)')
ANY_NUMBER = re.compile(r'(?<![\d.\-/年月])[A-Za-z]{0,3}\d{6,}[Xx]?(?![\d.\-/:年月])')
HIDDEN = {'name': '[姓名]', 'id': '[证件号]', 'phone': '[电话]'}


def _part(token, text, a, b):
    """这段文字里第 a 到 b 个字在图上的位置，左右各放宽一点。"""
    from .parse import spans
    sp = spans(text)
    lo, hi = sp[a][0], sp[b - 1][1]
    q = token['box']
    grow = .35 * abs(q[3][1] - q[0][1]) / max(1, abs(q[1][0] - q[0][0]))
    lo, hi = max(-.02, lo - grow), min(1.02, hi + grow)
    lerp = lambda p, r, t: [round(p[0] + (r[0] - p[0]) * t, 1), round(p[1] + (r[1] - p[1]) * t, 1)]
    return [lerp(q[0], q[1], lo), lerp(q[0], q[1], hi), lerp(q[3], q[2], hi), lerp(q[3], q[2], lo)]


def _alike(name, text):
    """名字在别处又出现（没有"姓名"两个字提示，识别还可能错一个字）。返回起止位置或 None。"""
    i = text.find(name)
    if i >= 0:
        return i, i + len(name)
    if len(name) >= 3:
        for i in range(len(text) - len(name) + 1):
            part = text[i:i + len(name)]
            # 错一个字也算，但前面不能还连着别的汉字，免得把"仅供测试"当成"李测试"
            if sum(a != b for a, b in zip(part, name)) == 1 and NAME.fullmatch(part) and not re.match('[一-鿿]', text[i - 1:i] if i else ''):
                return i, i + len(name)
    return None


def find(tokens, table=None):
    """返回 {'patient': {字段: {...}}, 'pii': [{type, text, box}]}。

    table 是表格第一行和最后一行的高度。姓名没找准，或者有"电话："这样的字头却没读到内容时，
    不敢只遮一小块：表格以外的字全部遮住。
    """
    patient, pii = {}, []
    texts = [unicodedata.normalize('NFKC', t['text']) for t in tokens]
    cy = [sum(p[1] for p in t['box']) / 4 for t in tokens]
    height = [abs(t['box'][3][1] - t['box'][0][1]) for t in tokens]

    def right_of(i):
        near = [j for j in range(len(tokens)) if j != i and abs(cy[j] - cy[i]) < .6 * max(height[i], 8) and tokens[j]['box'][0][0] >= tokens[i]['box'][1][0] - 5]
        return min(near, key=lambda j: tokens[j]['box'][0][0], default=None)

    def add(role, i, a, b):
        raw = texts[i][a:b]
        lead = len(raw) - len(raw.lstrip())
        value = raw.strip()
        a, b = a + lead, a + lead + len(value)
        if not value:
            return
        if role == 'name':
            m = NAME.match(value)
            if not m:
                return
            b, value = a + m.end(), m[0]
        elif role in ('id', 'phone'):
            m = re.match(r'[A-Za-z]{0,3}[\d\sXx*\-]{4,}', value)
            if not m:
                return
            b, value = a + len(m[0].rstrip()), re.sub(r'\s', '', m[0])
        elif role == 'sex':
            if value[0] not in '男女':
                return
            b, value = a + 1, value[0]
        elif role == 'age':
            m = re.match(r'\d{1,3}\s*(岁|月|天|Y|y)?', value)
            if not m:
                return
            b, value = a + m.end(), m[0]
        box = _part(tokens[i], texts[i], a, b)
        patient.setdefault(role, {'text': value, 'value': value, 'box': box, 'score': tokens[i]['score'], 'why': [] if tokens[i]['score'] >= .9 else ['low_score']})
        if role in HIDDEN:
            pii.append({'type': role, 'text': value, 'box': box, 'token': i})

    for i, text in enumerate(texts):
        hits = list(LABELS.finditer(text))
        if not hits:
            m = BARE.match(text)
            if m and m.end() == len(text):
                j = right_of(i)
                if j is not None and not LABELS.search(texts[j]):
                    add(_role(m), j, 0, len(texts[j]))
            continue
        for m, nxt in zip(hits, hits[1:] + [None]):
            role = _role(m)
            if not role:
                continue
            end = nxt.start() if nxt else len(text)
            if text[m.end():end].strip():
                add(role, i, m.end(), end)
            else:
                j = right_of(i)
                if j is not None and not LABELS.search(texts[j]):
                    add(role, j, 0, len(texts[j]))

    known = {(p['token'], p['type']) for p in pii}
    name = patient.get('name', {}).get('value')
    for i, text in enumerate(texts):
        m = NAME_SEX_AGE.search(text)
        spot = (m.start(1), m.end(1)) if m and not LABELS.search(text) else None
        if name and not spot:
            spot = _alike(name, text)
        if spot and (i, 'name') not in known:
            pii.append({'type': 'name', 'text': text[spot[0]:spot[1]], 'box': _part(tokens[i], text, *spot), 'token': i})
        for m in LONG_NUMBER.finditer(text):
            role = 'phone' if len(m[0]) == 11 else 'id'
            if not any(p['token'] == i for p in pii if p['type'] in ('id', 'phone')):
                pii.append({'type': role, 'text': m[0], 'box': _part(tokens[i], text, m.start(), m.end()), 'token': i})
        for p in list(pii):
            if p['type'] in ('id', 'phone') and p['token'] != i and p['text'] in text.replace(' ', '') and (i, p['type']) not in known:
                pii.append({'type': p['type'], 'text': p['text'], 'box': _part(tokens[i], text, 0, len(text)), 'token': i})
                known.add((i, p['type']))
    # 字头没见过也不要紧：表格以外的地方，六位以上的数除了日期，一律当成号码遮住
    for i, text in enumerate(texts):
        if table is not None and table[0] - .8 * height[i] < cy[i] < table[1] + .8 * height[i]:
            continue
        for m in ANY_NUMBER.finditer(text):
            if any(p['token'] == i and p['type'] in ('id', 'phone') for p in pii):
                continue
            pii.append({'type': 'id', 'text': m[0], 'box': _part(tokens[i], text, m.start(), m.end()), 'token': i})
            if 'id' not in patient and re.search(r'号|ID|编', text[:m.start()]):
                patient['id'] = {'text': m[0], 'value': m[0], 'box': pii[-1]['box'], 'score': tokens[i]['score'], 'why': ['low_score']}
    for p in pii:
        p.pop('token', None)
    labels = {_role(m) for text in texts for m in list(LABELS.finditer(text)) + ([BARE.match(text)] if BARE.match(text) else [])} - {None}
    unsure = not name or patient['name']['why'] or (labels & set(HIDDEN)) - set(patient)
    if unsure:
        for t, y, h in zip(tokens, cy, height):
            if table is None or y < table[0] - 1.6 * h or y > table[1] + 1.6 * h:
                pii.append({'type': 'name', 'text': '', 'box': t['box']})
    return {'patient': patient, 'pii': pii}


def mask(role, text):
    """默认显示的样子：张**、****2711。"""
    if not text:
        return text
    if role == 'name':
        return text[0] + '*' * (len(text) - 1)
    if role in ('id', 'phone'):
        return '*' * max(0, len(text) - 4) + text[-4:] if len(text) > 6 else '*' * len(text)
    return text


def scrub(text, pii=()):
    """送出去（大模型、日志）之前：已知的个人信息和长得像证件号、手机号的数字，全部换掉。"""
    s = unicodedata.normalize('NFKC', text)
    for p in sorted(pii, key=lambda p: -len(p['text'])):
        if len(p['text']) >= 2:   # 空的是"整块遮住"的那种，没有具体文字
            s = s.replace(p['text'], HIDDEN[p['type']])
            if p['type'] == 'name':
                spot = _alike(p['text'], s)
                if spot:
                    s = s[:spot[0]] + HIDDEN['name'] + s[spot[1]:]
    s = NAME_SEX_AGE.sub(lambda m: m[0].replace(m[1], HIDDEN['name']), s)
    s = LONG_NUMBER.sub(lambda m: HIDDEN['phone' if len(m[0]) == 11 else 'id'], s)
    m = LABELS.search(s)
    if m and _role(m) in HIDDEN:  # 还带着"姓名："这类字头的，后面整段不要
        s = s[:m.start()] + HIDDEN[_role(m)]
    return s


def cover(img, boxes, H_inv=None):
    """把图上的个人信息涂成实心块。boxes 是拉平图上的四角；H_inv 把它们搬回原图。"""
    out = img.copy()
    for b in boxes:
        q = np.asarray(b, float)
        c = q.mean(0)
        q = c + (q - c) * [1.04, 1.25]
        if H_inv is not None:
            p = np.c_[q, np.ones(4)] @ np.asarray(H_inv).T
            q = p[:, :2] / p[:, 2:]
        cv2.fillPoly(out, [np.round(q).astype(np.int32)], (70, 70, 70))
    return out
