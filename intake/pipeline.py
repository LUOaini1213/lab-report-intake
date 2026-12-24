"""一张图片从头走到尾：校正、识别、分列、检查、（需要时）问大模型。"""
import datetime
import re
import time

import cv2
import numpy as np

from . import evidence, extract, imaging, model, names, parse, privacy, report

A_BIT_BLURRY = .05   # 认得勉强的字超过这个比例，就建议重拍
HOSPITAL = re.compile(r'[一-鿿（）()]{2,24}?(?:医院|卫生院|卫生服务中心|诊所|检验中心|医学中心)')


def heading(tokens):
    """抬头里的医院名和单子类型。"""
    hospital, kind = '', ''
    for t in sorted(tokens, key=lambda t: t['box'][0][1])[:14]:
        s = parse.clean(t['text'])
        m = HOSPITAL.search(s)
        if m and not hospital:
            hospital = m[0]
        for word in ('血常规', '血细胞分析', '生化'):
            if word in s and not kind:
                kind = '生化' if word == '生化' else '血常规'
    return hospital, kind


def kind_from_items(rows):
    order = [i['code'] for i in names.ITEMS]
    cut = order.index('ALT')
    codes = [r['code'] for r in rows if r['code']]
    return '血常规' if sum(order.index(c) < cut for c in codes) * 2 >= max(1, len(codes)) else '生化'


def from_evidence(ev, today=None, ask=None, **switches):
    """证据变成录入单。ask(row, pii, codes) 返回大模型的回答；不给就不问。"""
    today = today or datetime.date.today()
    rep = report.build(ev, today, **switches)
    rep['asked'] = 0
    if ask:
        codes = model.codes_for(rep)
        changed = False
        for row in rep['rows']:
            if model.wants_help(row):
                rep['asked'] += 1
                if model.apply(row, ask(row, rep['pii'], codes)):
                    changed = True
                    unit = row['fields']['unit']
                    allowed = names.BY_CODE[row['code']]['units'] if row['code'] else {}
                    if unit['value'] is None and len(allowed) == 1:
                        unit.update(value=next(iter(allowed)), why=['unit_guess'])
        if changed:
            clear_checks(rep)
            report.checks.check_all(rep, today, switches.get('use_arithmetic', True))
            for r in rep['rows']:
                for f in r['fields'].values():
                    f['why'] = list(dict.fromkeys(f['why']))
    rep['hospital'], rep['kind'] = heading(ev['tokens'])
    rep['kind'] = rep['kind'] or kind_from_items(rep['rows'])
    return rep


FROM_CHECKS = {'range_bad', 'range_odd', 'unit_unchecked', 'unit_not_usual', 'impossible', 'far', 'decimal', 'arrow_mismatch', 'no_arrow', 'sum', 'dup', 'date_order', 'date_future', 'date_old', 'date_missing'}


def clear_checks(rep):
    """数改过以后，由"检查"给出的理由要重算；由"看图"给出的理由（压着印章等）留着。"""
    for r in rep['rows']:
        r.pop('confirmed', None)
        for f in r['fields'].values():
            f['why'] = [w for w in f['why'] if w not in FROM_CHECKS]
    for d in rep['dates'].values():
        d['why'] = [w for w in d['why'] if w not in FROM_CHECKS]


def read_sheet(data, today=None, use_model=True):
    """上传的图片字节，返回 (录入单, 证据, 原图)。"""
    t0 = time.perf_counter()
    img = imaging.load(data)
    ev = evidence.gather(img)
    rep = from_evidence(ev, today, model.ask if use_model else None)
    rep['advice'] = advice(rep)
    place(rep, ev['H'], img.shape[1], img.shape[0])
    rep['seconds'] = round(time.perf_counter() - t0, 1)
    return rep, ev, img


def advice(rep):
    """整张单子该怎么办。"""
    if rep['refused']:
        return ['这张照片太糊，要人看的地方太多，所以一个数也没给。请重拍一张；实在没有清楚的，就手工录。']
    if not rep['rows']:
        return ['没认出表格。可能不是检验单，请重拍或者手工录。']
    out = ['照片偏糊，能重拍最好重拍一张。'] if rep['unclear'] > A_BIT_BLURRY else []
    return out + ([] if rep['header_found'] else ['没认出表头，每一行都请对着原图看一遍。'])


def place(rep, H, w, h):
    """给每个字段加上它在原图上的位置（按图宽图高归一到 0..1），界面用来框字。"""
    back = np.linalg.inv(np.asarray(H, float))

    def poly(box):
        return [[round(float(x) / w, 4), round(float(y) / h, 4)] for x, y in imaging.move_points(box, back)] if box else None

    for r in rep['rows']:
        for f in r['fields'].values():
            f['poly'] = poly(f.get('box'))
    for f in [*rep['dates'].values(), *rep['patient'].values(), *rep['pii']]:
        f['poly'] = poly(f.get('box'))
    for g in rep['gaps']:
        near = [f['poly'] for r in rep['rows'] if r['block'] == g['block'] for f in [r['fields']['item']] if f['poly']]
        g['poly'] = None
        rows = [r for r in rep['rows'] if r['block'] == g['block'] and r['fields']['item'].get('box')]
        if rows and near:
            b = min(rows, key=lambda r: abs(r['y'] - g['y']))
            dy = g['y'] - b['y']
            g['poly'] = poly([[x, y + dy] for x, y in b['fields']['item']['box']])


def covered(img, rep, H):
    """遮住姓名、证件号、电话的图，默认只给看这一张。"""
    back = np.linalg.inv(np.asarray(H, float))
    return privacy.cover(img, [p['box'] for p in rep['pii']], back)


def jpeg(img, quality=82):
    return cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def look_list(rep):
    """要人看的地方，一处一条。"""
    out = [(r['id'], k) for r in rep['rows'] for k, f in r['fields'].items() if f['why']]
    out += [('date', k) for k, f in rep['dates'].items() if f['why']]
    out += [('gap', str(i)) for i in range(len(rep['gaps']))]
    return out


__all__ = ['read_sheet', 'from_evidence', 'extract']
