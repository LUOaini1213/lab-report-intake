"""真的往一台 HAPI FHIR 服务器里写一遍，再读回来核对；断网、没权限、重复提交、答复丢了各试一次。

先起一台只在本机的测试服务器（要有 Docker）：
    docker run -d --rm --name lab-intake-hapi -p 127.0.0.1:18080:8080 hapiproject/hapi:v9.0.0-1
再跑：
    python scripts/hapi_roundtrip.py
用完停掉：
    docker stop lab-intake-hapi

写进去的是考试卷 60 张合成单子的标准答案（相当于护士都改对、确认过以后的样子）。
HAPI 默认不设登录，"没权限"这一项是在它前面放了一个要口令的小转发程序测的。
"""
import argparse
import http.client
import http.server
import json
import pathlib
import sys
import threading
import time
import urllib.parse

import httpx

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from intake import checks, fhir, names  # noqa: E402
from intake.server import TELL, Failed, Server  # noqa: E402

KIND = {'CBC': '血常规', 'BIO': '生化'}
HOSPITAL = '示例市虚构医院'


def confirmed(t):
    """标准答案变成确认后的录入单。"""
    rows = []
    for r in t['rows']:
        op = r['result'][0] if r['result'][0] in '<>' else ''
        value = r['result'].lstrip('<>')
        rows.append({'code': r['code'], 'op': op, 'value': value, 'unit': r['unit'], 'low': r['low'], 'high': r['high'],
                     'level': checks.level(value, r['low'], r['high']), 'name': names.BY_CODE[r['code']]['zh']})
    return {'hospital': HOSPITAL + t['layout'], 'kind': KIND[t['kind']], 'patient': t['patient'], 'dates': t['dates'], 'rows': rows}


class Gate(http.server.BaseHTTPRequestHandler):
    """放在 HAPI 前面的小转发程序：查口令；也能故意在转发之后不答复。"""
    target, token, swallow = '', 'demo-token', False
    protocol_version = 'HTTP/1.1'

    def forward(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        if self.headers.get('Authorization') != 'Bearer ' + Gate.token:
            self.send_response(403)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        u = urllib.parse.urlparse(Gate.target)
        c = http.client.HTTPConnection(u.hostname, u.port, timeout=60)
        c.request(self.command, u.path + self.path, body or None, {k: v for k, v in self.headers.items() if k.lower() in ('accept', 'content-type')})
        r = c.getresponse()
        data = r.read()
        if Gate.swallow and self.command == 'POST':   # 服务器已经写完了，答复在半路丢了
            Gate.swallow = False
            self.connection.close()
            self.close_connection = True
            return
        self.send_response(r.status)
        self.send_header('Content-Type', r.getheader('Content-Type', ''))
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = forward

    def log_message(self, *a):
        pass


def totals(base):
    # HAPI 会把同样的查询缓存一分钟，数个数时要它现查
    get = lambda kind: httpx.get(f'{base}/{kind}', params={'_summary': 'count', '_security': f"{fhir.TEST_DATA['system']}|HTEST"}, headers={'Cache-Control': 'no-cache'}, timeout=60, trust_env=False).json()['total']
    return {k: get(k) for k in ('Patient', 'Observation', 'DiagnosticReport')}


def attempt(server, bundle):
    try:
        return server.write(bundle)['how']
    except Failed as e:
        return e.why


def main(base, split):
    truth = json.loads((ROOT / 'data' / split / 'truth.json').read_text(encoding='utf-8'))
    about = httpx.get(base + '/metadata', timeout=60, trust_env=False).json()
    out = {'server': f"{about['software']['name']} {about['software']['version']}", 'fhir_version': about['fhirVersion'], 'sheets_from': split}
    before = totals(base)
    bundles = [fhir.bundle(confirmed(t)) for t in truth]
    out['library_problems'] = sum(len(fhir.problems(b)) for b in bundles)
    hapi = Server(base, timeout=90)
    t0, how, compared, wrong = time.time(), [], 0, []
    for t, b in zip(truth, bundles):
        try:
            r = hapi.write(b)
            how.append(r['how'])
            compared += r['compared']
        except Failed as e:
            how.append(e.why)
            wrong.append([t['image'], e.why, e.detail])
    after = totals(base)
    out['first_time'] = {'sheets': len(bundles), 'results': {h: how.count(h) for h in sorted(set(how))}, 'values_compared': compared, 'differences': wrong,
                         'created': {k: after[k] - before[k] for k in after}, 'seconds_per_sheet': round((time.time() - t0) / len(bundles), 2)}
    print(out['first_time'])

    # 按 R4 的定义逐条查：fhir.resources 只查结构，不查"状态只能填哪几个词"这类规定
    issues = {'error': 0, 'fatal': 0, 'warning': 0}
    said = {}
    n = 0
    for b in bundles[:4]:
        for e in b['entry']:
            r = json.loads(fhir.dumps(e['resource']))
            for key in ('subject', 'result'):   # 单独查一条时，指向同一批里别的资源的引用先去掉
                r.pop(key, None)
            a = httpx.post(f"{base}/{r['resourceType']}/$validate", content=json.dumps(r).encode(), headers={'Content-Type': 'application/fhir+json'}, timeout=120, trust_env=False).json()
            n += 1
            for i in a.get('issue', []):
                if i['severity'] in issues:
                    issues[i['severity']] += 1
                    said.setdefault(i['severity'] + '：' + i.get('diagnostics', '')[:140], 0)
                    said[i['severity'] + '：' + i.get('diagnostics', '')[:140]] += 1
    out['validated_against_r4'] = {'resources': n, **issues, 'most_common': sorted(said.items(), key=lambda kv: -kv[1])[:6]}
    print(out['validated_against_r4'])

    # 四种意外，加上"同一张单子数值不同"
    again = [attempt(hapi, b) for b in bundles]
    out['second_time'] = {'results': {h: again.count(h) for h in sorted(set(again))}, 'created': {k: totals(base)[k] - after[k] for k in after}}
    print(out['second_time'])
    out['offline'] = attempt(Server('http://127.0.0.1:9/fhir', timeout=5), bundles[0])
    Gate.target = base
    gate = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Gate)
    threading.Thread(target=gate.serve_forever, daemon=True).start()
    front = f'http://127.0.0.1:{gate.server_port}'
    out['wrong_token'] = attempt(Server(front, token='someone-else', timeout=30), bundles[0])
    out['right_token'] = attempt(Server(front, token=Gate.token, timeout=60), bundles[0])
    fresh = confirmed(truth[0])
    fresh['dates'] = {'sampled': '2026-12-20 08:00', 'reported': '2026-12-20 09:00'}
    b, start = fhir.bundle(fresh), totals(base)
    Gate.swallow = True
    first = attempt(Server(front, token=Gate.token, timeout=60), b)
    middle = totals(base)
    second = attempt(Server(front, token=Gate.token, timeout=60), b)
    out['answer_lost'] = {'first': first, 'second': second, 'reports_created_by_first': middle['DiagnosticReport'] - start['DiagnosticReport'],
                          'reports_created_by_second': totals(base)['DiagnosticReport'] - middle['DiagnosticReport']}
    changed = confirmed(truth[0])
    changed['rows'][0]['value'] = str(fhir.Decimal(changed['rows'][0]['value']) + 1)
    out['same_sheet_other_value'] = attempt(hapi, fhir.bundle(changed))
    gate.shutdown()
    out['what_people_see'] = {k: TELL[k] for k in ('offline', 'no_permission', 'timeout', 'already', 'mismatch')}
    (ROOT / 'results/hapi.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps({k: out[k] for k in ('offline', 'wrong_token', 'right_token', 'answer_lost', 'same_sheet_other_value')}, ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://127.0.0.1:18080/fhir')
    ap.add_argument('--split', default='exam2')
    a = ap.parse_args()
    main(a.base.rstrip('/'), a.split)
