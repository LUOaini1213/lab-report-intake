"""大模型只能抄不能编；送出去的文字里没有个人信息；没开大模型照样能走。"""
import json

import httpx
from conftest import TODAY, evidence, sheet_tokens

from intake import model, names, pipeline


def odd_sheet():
    return evidence(sheet_tokens(change={(9, 0): '血小板总计', (9, 1): ' '}))


def test_values_must_be_copied_whole():
    line = '大型血小板比值 | 22.5 | % | 13.0-43.0'
    assert model.really_there('22.5', line)
    assert not model.really_there('2.5', line)       # 22.5 里抠出来的 2.5 不算
    assert not model.really_there('22', line)
    assert not model.really_there('23.5', line)
    assert model.really_there('13.0-43.0', line)
    assert not model.really_there('', line)


def test_answer_is_used_only_after_the_program_checks_it():
    calls = []

    def answer(row, pii, codes):
        calls.append((row['fields']['item']['text'], codes))
        return {'item': 'PLT', 'result': '98', 'unit': '10^9/L', 'ref': '125-350'}

    rep = pipeline.from_evidence(odd_sheet(), TODAY, answer)
    assert [c[0] for c in calls] == ['血小板总计'] and rep['asked'] == 1
    row = next(r for r in rep['rows'] if r['code'] == 'PLT')
    assert 'model' in row['fields']['item']['why']   # 大模型填的一律要人看
    assert row['fields']['result']['value'] == '98'


def test_unrelated_item_is_refused():
    rep = pipeline.from_evidence(odd_sheet(), TODAY, lambda *a: {'item': 'HGB', 'result': '', 'unit': '', 'ref': ''})
    assert sum(r['code'] == 'HGB' for r in rep['rows']) == 1
    assert [r['fields']['item']['why'] for r in rep['rows'] if r['fields']['item']['text'].startswith('血小板总计')][0] != ['model']


def test_missing_result_is_never_invented():
    ev = evidence(sheet_tokens(change={(9, 0): '血小板总计', (9, 1): ' ', (9, 2): ' '}))
    rep = pipeline.from_evidence(ev, TODAY, lambda *a: {'item': 'PLT', 'result': '180', 'unit': '10^9/L', 'ref': '125-350'})
    assert next(r for r in rep['rows'] if r['code'] == 'PLT')['fields']['result']['value'] is None


def test_what_is_sent_has_no_personal_data():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={'message': {'content': json.dumps({'item': 'NONE', 'result': '', 'unit': '', 'ref': ''})}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    tokens = sheet_tokens(change={(9, 0): '血小板总计张样例', (9, 1): ' '})
    pipeline.from_evidence(evidence(tokens), TODAY, lambda row, pii, codes: model.ask(row, pii, codes, client))
    text = json.dumps(sent, ensure_ascii=False)
    assert len(sent) == 1 and '血小板总计' in text
    for secret in ('张样例', '0000123456', '10012345678'):
        assert secret not in text
    assert sent[0]['options']['temperature'] == 0 and sent[0]['think'] is False
    assert sent[0]['format']['properties']['item']['enum'][-1] == 'NONE'


def test_no_model_running_is_fine():
    def refuse(request):
        raise httpx.ConnectError('no')

    client = httpx.Client(transport=httpx.MockTransport(refuse))
    rep = pipeline.from_evidence(odd_sheet(), TODAY, lambda row, pii, codes: model.ask(row, pii, codes, client))
    assert any(r['fields']['item']['why'] for r in rep['rows'])


def test_half_of_the_word_list_is_enough():
    rep = pipeline.from_evidence(evidence(sheet_tokens()), TODAY)
    codes = model.codes_for(rep)
    assert 'WBC' in codes and 'ALT' not in codes and len(codes) < len(names.ITEMS)
