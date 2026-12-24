"""测试用的假 FHIR 服务器，只会这里用到的几招。真的 HAPI 服务器另外测（scripts/hapi_roundtrip.py）。"""
import httpx

from intake.fhir import dumps, loads   # 小数位数要原样留着，和真的服务器一样


class FakeServer:
    def __init__(self):
        self.store, self.mode, self.n = {}, 'ok', 0

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handle))

    def _by_identifier(self, kind, query):
        system, value = query.split('=', 1)[1].split('|')
        return [r for r in self.store.values() if r['resourceType'] == kind and any(i['system'] == system and i['value'] == value for i in r['identifier'])]

    def handle(self, request):
        if self.mode == 'offline':
            raise httpx.ConnectError('refused')
        if self.mode == 'denied' or self.mode == 'token' and request.headers.get('authorization') != 'Bearer good':
            return httpx.Response(403, json={})
        if self.mode == 'broken':
            return httpx.Response(503, text='down')
        if self.mode == 'picky':
            return httpx.Response(422, json={'resourceType': 'OperationOutcome', 'issue': [{'diagnostics': '缺少必填项'}]})
        if request.method == 'POST':
            answer = self.transaction(loads(request.content))
            if self.mode == 'lost answer':   # 已经写进去了，答复在路上丢了
                self.mode = 'ok'
                raise httpx.ReadTimeout('no answer')
            return httpx.Response(200, json=answer)
        found = self._by_identifier('DiagnosticReport', 'identifier=' + request.url.params['identifier'])
        out = []
        for r in found:
            out += [r, self.store[r['subject']['reference']]] + [self.store[x['reference']] for x in r['result']]
        return httpx.Response(200, text=dumps({'resourceType': 'Bundle', 'entry': [{'resource': r} for r in out]}))

    def transaction(self, bundle):
        ids, answers = {}, []
        for e in bundle['entry']:
            r = e['resource']
            old = self._by_identifier(r['resourceType'], e['request']['ifNoneExist'])
            if old:
                ids[e['fullUrl']] = f"{r['resourceType']}/{old[0]['id']}"
                answers.append('200 OK')
            else:
                self.n += 1
                ids[e['fullUrl']] = f"{r['resourceType']}/{self.n}"
                self.store[ids[e['fullUrl']]] = {**r, 'id': str(self.n)}
                answers.append('201 Created')
        text = dumps(self.store)
        for url, ref in ids.items():
            text = text.replace(url, ref)
        self.store = loads(text)
        return {'resourceType': 'Bundle', 'entry': [{'response': {'status': s}} for s in answers]}

    def count(self, kind):
        return sum(r['resourceType'] == kind for r in self.store.values())
