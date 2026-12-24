"""逐条核对词表里的 LOINC 编码：到公开术语服务器 tx.fhir.org 查官方名称和状态。

只在改了编码之后需要重跑（要联网）。结果写进 intake/loinc.json，测试会拿它和词表比对。
"""
import datetime
import json
import pathlib
import time

import httpx

ROOT = pathlib.Path(__file__).resolve().parents[1]
URL = 'https://tx.fhir.org/r4/CodeSystem/$lookup'


def lookup(client, code):
    r = client.get(URL, params={'system': 'http://loinc.org', 'code': code, '_format': 'json'})
    r.raise_for_status()
    params = r.json()['parameter']
    plain = {p['name']: p['valueString'] for p in params if 'valueString' in p}
    status = None
    for p in params:
        if p['name'] == 'property':
            part = {q['name']: next(v for k, v in q.items() if k != 'name') for q in p['part']}
            if part.get('code') == 'STATUS':
                status = part.get('value')
    return {'display': plain['display'], 'version': plain['version'], 'status': status}


if __name__ == '__main__':
    items = json.loads((ROOT / 'intake/items.json').read_text(encoding='utf-8'))
    codes = {i['loinc']: i['code'] for i in items} | {'11502-2': '（整张报告）'}
    out = {'source': URL, 'checked_on': datetime.date.today().isoformat(), 'codes': {}}
    with httpx.Client(timeout=30) as client:
        for loinc, code in codes.items():
            out['codes'][loinc] = {'item': code, **lookup(client, loinc)}
            time.sleep(0.2)
    path = ROOT / 'intake/loinc.json'
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    for k, v in out['codes'].items():
        if v['status'] != 'ACTIVE':
            print('注意', k, v)
    print(len(codes), '个编码都查到了')
