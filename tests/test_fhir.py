"""转成 FHIR：结构合格、数值一位不差、没有诊断、重复提交不会写成两份、写不成说得清楚。"""
import copy
from decimal import Decimal

import pytest
from fake_fhir import FakeServer

from intake import fhir, names
from intake.server import Failed, Server

SHEET = {'hospital': '示例市虚构第一人民医院', 'kind': '血常规', 'patient': {'name': '张样例', 'sex': '女', 'age': '45岁', 'id': '0000123456', 'phone': '10012345678'},
         'dates': {'sampled': '2026-12-01 08:05', 'reported': '2026-12-01 10:30'},
         'rows': [{'code': 'WBC', 'op': '', 'value': '5.10', 'unit': '10^9/L', 'low': '3.5', 'high': '9.5', 'level': 'N', 'name': '白细胞计数'},
                  {'code': 'PLT', 'op': '', 'value': '98', 'unit': '10^9/L', 'low': '125', 'high': '350', 'level': 'L', 'name': '血小板计数'},
                  {'code': 'CRP', 'op': '<', 'value': '0.5', 'unit': 'mg/L', 'low': None, 'high': '10', 'level': 'N', 'name': 'C反应蛋白'},
                  {'code': 'A/G', 'op': '', 'value': '1.92', 'unit': '', 'low': '1.2', 'high': '2.4', 'level': 'N', 'name': '白球比'}]}


def parts(b, kind):
    return [e['resource'] for e in b['entry'] if e['resource']['resourceType'] == kind]


def test_structure_passes_the_library_check():
    b = fhir.bundle(SHEET)
    assert fhir.problems(b) == []
    assert [len(parts(b, k)) for k in ('Patient', 'Observation', 'DiagnosticReport')] == [1, 4, 1]
    broken = copy.deepcopy(b)
    del parts(broken, 'Observation')[0]['code']
    assert fhir.problems(broken)


def test_numbers_keep_their_printed_digits():
    text = fhir.dumps(fhir.bundle(SHEET))
    assert '"value": 5.10,' in text and '"value": 98,' in text
    again = [o for o in (e['resource'] for e in fhir.loads(text)['entry']) if o['resourceType'] == 'Observation'][0]
    assert str(again['valueQuantity']['value']) == '5.10'


def test_codes_units_and_ranges():
    wbc, plt, crp, ag = parts(fhir.bundle(SHEET), 'Observation')
    assert wbc['code']['coding'][0] == {'system': 'http://loinc.org', 'code': '6690-2', 'display': 'Leukocytes [#/volume] in Blood by Automated count'}
    assert wbc['valueQuantity'] == {'value': Decimal('5.10'), 'unit': '10^9/L', 'system': 'http://unitsofmeasure.org', 'code': '10*9/L'}
    assert plt['interpretation'][0]['coding'][0]['code'] == 'L'
    assert crp['valueQuantity']['comparator'] == '<' and 'low' not in crp['referenceRange'][0]
    assert ag['valueQuantity']['code'] == '{ratio}'
    assert wbc['effectiveDateTime'] == '2026-12-01T08:05:00+08:00'


def test_every_comparison_sign_is_kept():
    for printed, code in (('<', '<'), ('>', '>'), ('≤', '<='), ('≥', '>=')):
        s = {**SHEET, 'rows': [{**SHEET['rows'][2], 'op': printed}]}
        assert parts(fhir.bundle(s), 'Observation')[0]['valueQuantity']['comparator'] == code
        assert fhir.problems(fhir.bundle(s)) == []


def test_nothing_is_made_up_and_nothing_is_diagnosed():
    b = fhir.bundle(SHEET)
    assert 'birthDate' not in parts(b, 'Patient')[0]
    report = parts(b, 'DiagnosticReport')[0]
    assert 'conclusion' not in report and 'conclusionCode' not in report
    assert all(r['meta']['security'][0]['code'] == 'HTEST' for r in (e['resource'] for e in b['entry']))


def test_every_item_has_a_checked_code():
    for item in names.ITEMS:
        assert fhir.LOINC[item['loinc']]['status'] in ('ACTIVE', 'DISCOURAGED')
        assert set(item['units']) <= set(fhir.parse.UCUM)


def test_same_paper_same_key():
    other = copy.deepcopy(SHEET)
    other['rows'].reverse()
    key = lambda s: parts(fhir.bundle(s), 'DiagnosticReport')[0]['identifier'][0]['value']
    assert key(other) == key(SHEET)
    other['dates']['sampled'] = '2026-12-02 08:05'
    assert key(other) != key(SHEET)


@pytest.fixture
def fake():
    return FakeServer()


def send(fake, sheet=SHEET, token=None):
    return Server('http://fhir.test/fhir', token, fake.client()).write(fhir.bundle(sheet))


def test_write_and_read_back(fake):
    r = send(fake)
    assert r['how'] == 'written' and r['compared'] == 4 * 10 + 3
    assert (fake.count('Patient'), fake.count('Observation'), fake.count('DiagnosticReport')) == (1, 4, 1)


def test_sending_twice_writes_once(fake):
    send(fake)
    assert send(fake)['how'] == 'already'
    assert (fake.count('Patient'), fake.count('Observation'), fake.count('DiagnosticReport')) == (1, 4, 1)


def test_same_sheet_with_another_value_goes_back_to_a_person(fake):
    send(fake)
    other = copy.deepcopy(SHEET)
    other['rows'][0]['value'] = '5.70'
    with pytest.raises(Failed) as e:
        send(fake, other)
    assert e.value.why == 'mismatch' and '5.70' in e.value.detail and '5.1' in e.value.detail


def test_changed_on_the_way_is_noticed(fake):
    send(fake)
    for r in fake.store.values():
        if r['resourceType'] == 'Observation' and r['valueQuantity']['value'] == 98:
            r['valueQuantity']['value'] = 89
    with pytest.raises(Failed) as e:
        send(fake)
    assert e.value.why == 'mismatch'


def test_two_reports_with_the_same_number_are_noticed(fake):
    """服务器上不知怎么有了两份同号报告：不能挑一份就说写好了。"""
    send(fake)
    twin = next(r for r in fake.store.values() if r['resourceType'] == 'DiagnosticReport')
    fake.store['DiagnosticReport/twin'] = {**twin, 'id': 'twin'}
    with pytest.raises(Failed) as e:
        send(fake)
    assert e.value.why == 'mismatch' and '2 份同号报告' in e.value.detail


def test_answer_lost_after_writing(fake):
    fake.mode = 'lost answer'
    with pytest.raises(Failed) as e:
        send(fake)
    assert e.value.why == 'timeout'
    assert send(fake)['how'] == 'already' and fake.count('Observation') == 4


@pytest.mark.parametrize('mode,why', [('offline', 'offline'), ('denied', 'no_permission'), ('broken', 'server_error'), ('picky', 'rejected')])
def test_failures_are_told_apart(fake, mode, why):
    fake.mode = mode
    with pytest.raises(Failed) as e:
        send(fake)
    assert e.value.why == why
    if mode == 'picky':
        assert '缺少必填项' in e.value.detail


def test_token_is_sent(fake):
    fake.mode = 'token'
    with pytest.raises(Failed):
        send(fake)
    assert send(fake, token='good')['how'] == 'written'
