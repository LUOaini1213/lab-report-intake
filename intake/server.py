"""和医院的 FHIR 服务器打交道：写进去，再读回来逐项核对。写不成就说清楚为什么，单子退回人工，本机不丢。"""
import httpx

from . import fhir

TELL = {
    'written': '已写入，读回来逐项核对一致。',
    'already': '服务器上已经有这张单子，内容一致，没有重复写入。',
    'offline': '连不上医院系统。单子还存在本机，没有丢。等网络恢复后再点一次提交；着急的话先按原来的办法手工录。',
    'timeout': '对方迟迟没有答复，不知道写进去没有。再点一次提交就行：程序会先认出是不是同一张单子，不会写成两份。',
    'no_permission': '没有写入权限，对方拒绝了。请找信息科开通；这张单子先按原来的办法手工录。',
    'rejected': '对方不收这份数据。单子已退回人工，请把下面的原因告诉信息科。',
    'server_error': '对方系统出错了。单子还存在本机，请稍后再试，或先手工录。',
    'mismatch': '写进去的和读回来的不一样，或者服务器上已有同一张单子但数值不同。请人工核对，不要当作已完成。',
}

SHORT = {'written': '写入成功', 'already': '系统里已有这一张，没有重复写', 'offline': '连不上', 'timeout': '没等到答复', 'no_permission': '没有权限',
         'rejected': '对方不收', 'server_error': '对方系统出错', 'mismatch': '读回来不一致'}   # 操作记录里用的短说法


class Failed(Exception):
    def __init__(self, why, detail=''):
        super().__init__(TELL[why])
        self.why, self.detail = why, detail


class Server:
    def __init__(self, base, token=None, client=None, timeout=20):
        self.base = base.rstrip('/')
        head = {'Accept': 'application/fhir+json'}
        if token:
            head['Authorization'] = 'Bearer ' + token
        self.http = client or httpx.Client(timeout=timeout, trust_env=False)
        self.head = head

    def _call(self, method, path, **kw):
        try:
            r = self.http.request(method, self.base + path, headers={**self.head, **kw.pop('headers', {})}, **kw)
        except httpx.ConnectError as e:
            raise Failed('offline', type(e).__name__) from e
        except (httpx.TimeoutException, httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError) as e:
            raise Failed('timeout', type(e).__name__) from e
        if r.status_code in (401, 403):
            raise Failed('no_permission', f'对方返回 {r.status_code}')
        if r.status_code >= 500:
            raise Failed('server_error', f'对方返回 {r.status_code}')
        if r.status_code >= 400:
            raise Failed('rejected', f'对方返回 {r.status_code}：{_said(r)}')
        return fhir.loads(r.text) if r.text.strip() else {}

    def write(self, bundle):
        """写一张单子，马上读回来核对。返回 {'how': 'written' 或 'already', 'compared': 核对了几项}。"""
        answer = self._call('POST', '', content=fhir.dumps(bundle).encode(), headers={'Content-Type': 'application/fhir+json'})
        codes = [e['response']['status'][:3] for e in answer.get('entry', [])]
        differences, compared = self.compare(bundle)
        if differences:
            raise Failed('mismatch', '；'.join(differences[:5]))
        return {'how': 'written' if '201' in codes else 'already', 'compared': compared, 'created': codes.count('201')}

    def fetch(self, bundle):
        """按编号把这张报告、病人和全部结果读回来。"""
        sent = {e['resource']['resourceType']: e['resource'] for e in bundle['entry']}
        rid = sent['DiagnosticReport']['identifier'][0]
        # 有的服务器会缓存同样的查询（HAPI 缓存一分钟），刚写完就查要现查的
        found = self._call('GET', '/DiagnosticReport', headers={'Cache-Control': 'no-cache'}, params=[('identifier', f"{rid['system']}|{rid['value']}"), ('_include', 'DiagnosticReport:result'),
                                                              ('_include', 'DiagnosticReport:subject'), ('_count', '100')])
        return [e['resource'] for e in found.get('entry', [])]

    def compare(self, bundle):
        """返回 (不一致的说明, 核对了几个值)。"""
        back = self.fetch(bundle)
        reports = [r for r in back if r['resourceType'] == 'DiagnosticReport']
        if len(reports) != 1:
            return [f'服务器上找到 {len(reports)} 份同号报告'], 0
        want = {o['code']: o for e in bundle['entry'] if e['resource']['resourceType'] == 'Observation' for o in [fhir.comparable(e['resource'])]}
        have = {o['code']: o for r in back if r['resourceType'] == 'Observation' for o in [fhir.comparable(r)]}
        out, n = [], 0
        for code in sorted(set(want) | set(have)):
            if code not in have or code not in want:
                out.append(f"{(want.get(code) or have.get(code))['name']} 只有一边有")
                continue
            for k, v in want[code].items():
                n += 1
                if have[code][k] != v:
                    out.append(f"{want[code]['name']} 的 {k}：写的是 {v}，读回来是 {have[code][k]}")
        sent_p = next(e['resource'] for e in bundle['entry'] if e['resource']['resourceType'] == 'Patient')
        back_p = next((r for r in back if r['resourceType'] == 'Patient'), {})
        for k in ('gender', 'name', 'telecom'):
            n += 1
            if [{**x} for x in _plain(sent_p.get(k))] != [{**x} for x in _plain(back_p.get(k))]:
                out.append(f'病人信息的 {k} 不一致')
        return out, n


def _plain(x):
    return x if isinstance(x, list) else [{'value': x}]


def _said(r):
    """从对方的答复里取出能看懂的原因。"""
    try:
        issues = r.json().get('issue', [])
        return '；'.join(i.get('diagnostics', '')[:160] for i in issues[:3])
    except ValueError:
        return r.text[:160]
