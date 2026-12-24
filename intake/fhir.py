"""确认过的录入单，转成医院常用的 HL7 FHIR R4 格式：一位病人、一份报告、每个项目一条结果。

- 用 fhir.resources 检查结构（它没有单独的 R4 包，用 R4B；这三种资源在 R4B 里和 R4 相同），
  再由 HAPI 的 R4 服务收一遍、按 R4 定义查一遍（scripts/hapi_roundtrip.py）。
- 单子上只有年龄没有生日，就不填生日，不编。
- 只写"高于/低于单子上印的范围"，不写任何诊断。
"""
import hashlib
import json
import pathlib
import re
import uuid
from decimal import Decimal

from . import names, parse

LOINC = json.loads((pathlib.Path(__file__).parent / 'loinc.json').read_text(encoding='utf-8'))['codes']
HERE = 'http://example.org/lab-report-intake'   # 演示用的命名空间，不是任何医院的
UCUM = 'http://unitsofmeasure.org'
OBS_FLAG = 'http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation'
FLAG = {'H': 'High', 'L': 'Low', 'N': 'Normal'}
# 官方规定的"测试用健康数据"标记，免得合成单子混进真数据里
TEST_DATA = {'system': 'http://terminology.hl7.org/CodeSystem/v3-ActReason', 'code': 'HTEST', 'display': 'test health data'}
TZ = '+08:00'


def when(text):
    """'2026-11-04 07:34' 变成 FHIR 的时间；只有日期就只写日期。"""
    return text.replace(' ', 'T') + ':00' + TZ if text and ' ' in text else text


def sheet_key(hospital, patient_id, dates, codes):
    """同一张纸无论传几次，算出来都一样。服务器靠它认出重复。"""
    raw = '|'.join([hospital, patient_id or '', dates.get('sampled') or '', dates.get('reported') or '', ','.join(sorted(codes))])
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def quantity(value, unit):
    """数量：数值保持单子上印的小数位数。"""
    q = {'value': Decimal(value)}
    if unit:
        q['unit'] = unit
    q.update(system=UCUM, code=parse.UCUM[unit or ''])
    return q


def bundle(sheet, synthetic=True):
    """sheet: {hospital, kind, patient{name,sex,id,phone}, dates{sampled,reported}, rows[{code,op,value,unit,low,high,level,name}]}"""
    p, dates = sheet['patient'], sheet['dates']
    key = sheet_key(sheet['hospital'], p.get('id'), dates, [r['code'] for r in sheet['rows']])
    meta = {'security': [TEST_DATA]} if synthetic else None
    from_hospital = {'display': sheet['hospital']}
    patient_url, entries = 'urn:uuid:' + str(uuid.uuid5(uuid.NAMESPACE_URL, key + 'patient')), []

    def add(url, resource, identifier):
        if meta:
            resource = {'resourceType': resource['resourceType'], 'meta': meta, **{k: v for k, v in resource.items() if k != 'resourceType'}}
        entries.append({'fullUrl': url, 'resource': resource, 'request': {
            'method': 'POST', 'url': resource['resourceType'], 'ifNoneExist': f"identifier={identifier['system']}|{identifier['value']}"}})

    pid = {'system': HERE + '/outside-patient-id', 'value': hashlib.sha256((sheet['hospital'] + (p.get('id') or p.get('name') or '')).encode()).hexdigest()[:24]}
    patient = {'resourceType': 'Patient', 'identifier': [pid]}
    if p.get('id'):
        patient['identifier'].append({'system': HERE + '/printed-number', 'value': p['id'], 'assigner': from_hospital})
    if p.get('name'):
        patient['name'] = [{'text': p['name']}]
    if p.get('phone'):
        patient['telecom'] = [{'system': 'phone', 'value': p['phone']}]
    patient['gender'] = {'男': 'male', '女': 'female'}.get(p.get('sex'), 'unknown')
    add(patient_url, patient, pid)

    results = []
    note = [{'text': '由外院纸质检验单录入，录入和复核各一人。高低只和单子上印的参考范围比较，不是诊断。'}]
    for r in sheet['rows']:
        oid = {'system': HERE + '/result', 'value': f"{key}-{names.BY_CODE[r['code']]['loinc']}"}
        loinc = names.BY_CODE[r['code']]['loinc']
        value = quantity(r['value'], r['unit'])
        if r.get('op'):
            value = {'value': value.pop('value'), 'comparator': {'≤': '<=', '≥': '>='}.get(r['op'], r['op']), **value}
        obs = {'resourceType': 'Observation', 'identifier': [oid], 'status': 'final',
               'category': [{'coding': [{'system': 'http://terminology.hl7.org/CodeSystem/observation-category', 'code': 'laboratory', 'display': 'Laboratory'}]}],
               'code': {'coding': [{'system': 'http://loinc.org', 'code': loinc, 'display': LOINC[loinc]['display']}], 'text': r['name']},
               'subject': {'reference': patient_url}, 'performer': [from_hospital], 'valueQuantity': value, 'note': note}
        if dates.get('sampled'):
            obs['effectiveDateTime'] = when(dates['sampled'])
        if dates.get('reported') and ' ' in dates['reported']:
            obs['issued'] = when(dates['reported'])
        if r.get('level'):
            obs['interpretation'] = [{'coding': [{'system': OBS_FLAG, 'code': r['level'], 'display': FLAG[r['level']]}]}]
        limits = {side: quantity(r[side], r['unit']) for side in ('low', 'high') if r.get(side) is not None}
        if limits:
            obs['referenceRange'] = [limits]
        url = 'urn:uuid:' + str(uuid.uuid5(uuid.NAMESPACE_URL, oid['value']))
        results.append({'reference': url, 'display': r['name']})
        add(url, obs, oid)

    rid = {'system': HERE + '/report', 'value': key}
    report = {'resourceType': 'DiagnosticReport', 'identifier': [rid], 'status': 'final',
              'category': [{'coding': [{'system': 'http://terminology.hl7.org/CodeSystem/v2-0074', 'code': 'LAB', 'display': 'Laboratory'}]}],
              'code': {'coding': [{'system': 'http://loinc.org', 'code': '11502-2', 'display': LOINC['11502-2']['display']}], 'text': sheet['kind']},
              'subject': {'reference': patient_url}, 'performer': [from_hospital], 'result': results}
    if dates.get('sampled'):
        report['effectiveDateTime'] = when(dates['sampled'])
    if dates.get('reported') and ' ' in dates['reported']:
        report['issued'] = when(dates['reported'])
    add('urn:uuid:' + str(uuid.uuid5(uuid.NAMESPACE_URL, key)), report, rid)
    return {'resourceType': 'Bundle', 'type': 'transaction', 'entry': entries}


def dumps(obj, indent=None):
    """写成 JSON。小数照单子上的位数写：5.10 不会变成 5.1。"""
    s = json.dumps(obj, ensure_ascii=False, indent=indent, default=lambda d: f'@@{d}@@' if isinstance(d, Decimal) else str(d))
    return re.sub(r'"@@(-?[\d.]+)@@"', r'\1', s)


def loads(text):
    return json.loads(text, parse_float=Decimal, parse_int=Decimal)


def problems(b):
    """用 fhir.resources 检查结构。返回问题列表，空的就是没问题。"""
    from fhir.resources.R4B.bundle import Bundle
    try:
        Bundle.model_validate_json(dumps(b))
        return []
    except ValueError as e:
        return [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()] if hasattr(e, 'errors') else [str(e)]


def comparable(obs):
    """一条结果里要核对的内容，写进去和读回来比这些。"""
    q = obs.get('valueQuantity', {})
    rng = (obs.get('referenceRange') or [{}])[0]
    limit = lambda side: str(rng[side]['value']) if side in rng else None
    return {'code': obs['code']['coding'][0]['code'], 'name': obs['code'].get('text'), 'op': q.get('comparator', ''), 'value': str(q.get('value')),
            'unit': q.get('code'), 'low': limit('low'), 'high': limit('high'),
            'level': (obs.get('interpretation') or [{'coding': [{}]}])[0]['coding'][0].get('code'),
            'sampled': _same_moment(obs.get('effectiveDateTime')), 'reported': _same_moment(obs.get('issued'))}


def _same_moment(text):
    """同一时刻可能有几种写法（带不带毫秒、用哪个时区），换成一种再比。"""
    if not text or 'T' not in text:
        return text
    import datetime
    return datetime.datetime.fromisoformat(text.replace('Z', '+00:00')).astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
