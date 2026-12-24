"""流程和权限：没看完交不出去，自己不能复核自己，写不成单子不丢，记录改过查得出，按人删除删得净。"""
import datetime
import io
import json
import re

import numpy as np
import pytest
from conftest import TODAY
from fake_fhir import FakeServer
from fastapi.testclient import TestClient
from PIL import Image

from intake import roles
from intake.app import create_app
from intake.server import Server

SECRETS = ['张样例', '0000123456', '10012345678']


def picture(shade=255):
    b = io.BytesIO()
    Image.fromarray(np.full((60, 80, 3), shade, np.uint8)).save(b, 'JPEG')
    return b.getvalue()


@pytest.fixture
def fake():
    return FakeServer()


@pytest.fixture
def desk(tmp_path, fake_reader, fake):
    """一间开着门的录入台，三个角色各有一个浏览器。"""
    app = create_app(tmp_path, Server('http://fhir.test/fhir', client=fake.client()), use_model=False, reader=fake_reader, today=lambda: TODAY, spot_seed=1, wait=True)

    class Desk:
        store, flow, folder = app.state.store, app.state.flow, tmp_path

        def __init__(self):
            self.entry, self.review, self.admin = (self.client(w) for w in ('entry', 'review', 'admin'))

        @staticmethod
        def client(who=None):
            c = TestClient(app)
            if who:
                c.post('/api/login', json={'who': who})
            return c

        def upload(self, shade=255):
            return self.entry.post('/api/reports', files={'file': ('a.jpg', picture(shade), 'image/jpeg')}).json()['id']

        def sheet(self, rid, who=None):
            return (who or self.entry).get(f'/api/reports/{rid}').json()

        def look_all(self, rid):
            for r, f in self.sheet(rid)['open']:
                body = {'gap': f, 'do': 'ok'} if r == 'gap' else {'row': r, 'field': f, 'do': 'ok'}
                assert self.entry.post(f'/api/reports/{rid}/touch', json=body).status_code == 200

        def to_review(self, shade=255):
            rid = self.upload(shade)
            self.look_all(rid)
            assert self.entry.post(f'/api/reports/{rid}/hand_over', json={'same_person': True}).status_code == 200
            return rid
    return Desk()


def test_the_whole_way(desk, fake):
    rid = desk.upload()
    s = desk.sheet(rid)
    assert s['status'] == '待录入核对' and s['open']
    desk.look_all(rid)
    assert desk.entry.post(f'/api/reports/{rid}/hand_over', json={'same_person': True}).status_code == 200
    r = desk.review.post(f'/api/reports/{rid}/submit').json()
    assert r['how'] == 'written' and r['compared'] == 10 * 10 + 3
    assert desk.sheet(rid)['status'] == '已写入' and fake.count('Observation') == 10
    text = desk.review.get(f'/api/reports/{rid}/summary').json()
    assert text['state'] == '草稿' and '共 10 项' in text['zh'] and '血小板计数 98' in text['zh'] and 'Platelet count 98' in text['en'] and '不是诊断' in text['zh']
    assert desk.review.post(f'/api/reports/{rid}/summary').json()['state'] == '已确认，可以发出'
    assert '10*9/L' in desk.review.get(f'/api/reports/{rid}/fhir').text


def test_summary_lists_high_and_low_and_counts_the_rest():
    """偏高、偏低、在范围里、没印范围的，四种加起来正好是全部，一项都不能漏说。"""
    from intake import summary
    row = lambda code, value, low, high, level: {'code': code, 'op': '', 'value': value, 'unit': 'mmol/L', 'low': low, 'high': high, 'level': level}
    rows = [row('GLU', '8.90', '3.9', '6.1', 'H'), row('TC', '6.02', None, '5.2', 'H'), row('K', '3.10', '3.5', '5.3', 'L'), row('NA', '141', '137', '147', 'N'), row('CL', '103', None, None, None)]
    zh, en = summary.write({'rows': rows, 'kind': '生化', 'dates': {'sampled': '2026-12-01 08:05'}})
    assert '共 5 项' in zh and '高于单子上参考范围的有 2 项：葡萄糖 8.90 mmol/L（单子上的范围是 3.9–6.1）；胆固醇 6.02' in zh.replace('总胆固醇', '胆固醇')
    assert '低于单子上参考范围的有 1 项：钾 3.10' in zh and '其余 1 项在范围内' in zh and '另有 1 项单子上没印参考范围' in zh
    assert '5 results' in en and '2 above' in en and '1 below' in en and 'The other 1' in en and '1 results have no printed range' in en


def test_cannot_hand_over_with_open_items(desk):
    rid = desk.upload()
    r = desk.entry.post(f'/api/reports/{rid}/hand_over', json={'same_person': True})
    assert r.status_code == 400 and '还有' in r.json()['error']
    desk.look_all(rid)
    r = desk.entry.post(f'/api/reports/{rid}/hand_over', json={'same_person': False})
    assert r.status_code == 400 and '病人' in r.json()['error']


def test_cannot_submit_before_hand_over(desk, fake):
    rid = desk.upload()
    assert desk.review.post(f'/api/reports/{rid}/submit').status_code == 409
    assert fake.store == {}


def test_nobody_reviews_their_own_entry(desk, fake):
    rid = desk.to_review()
    desk.store.save(rid, entered_by='复核员乙')
    assert desk.review.post(f'/api/reports/{rid}/submit').status_code == 403
    assert fake.store == {}


def test_a_typo_by_a_person_is_questioned_too(desk):
    rid = desk.upload()
    r = next(r for r in desk.sheet(rid)['rows'] if r['code'] == 'RBC')['id']
    touch = lambda **b: desk.entry.post(f'/api/reports/{rid}/touch', json={'row': r, 'field': 'result', **b})
    s = touch(do='edit', value='45.0').json()
    assert [r, 'result'] in s['open']
    why = next(x for x in s['rows'] if x['id'] == r)['fields']['result']['why']
    assert 'impossible' in why and 'sum' in why
    s = touch(do='edit', value='4.50').json()
    assert [r, 'result'] not in s['open']
    assert touch(do='edit', value='四点五').status_code == 400


def test_edits_change_what_is_written(desk, fake):
    rid = desk.upload()
    r = next(r for r in desk.sheet(rid)['rows'] if r['code'] == 'PLT')['id']
    s = desk.entry.post(f'/api/reports/{rid}/touch', json={'row': r, 'field': 'result', 'do': 'edit', 'value': '99'}).json()
    assert next(x for x in s['rows'] if x['id'] == r)['level'] == 'L'
    desk.look_all(rid)
    desk.entry.post(f'/api/reports/{rid}/hand_over', json={'same_person': True})
    desk.review.post(f'/api/reports/{rid}/submit')
    assert any(o.get('valueQuantity', {}).get('value') == 99 for o in fake.store.values())


def test_send_back(desk):
    rid = desk.to_review()
    assert desk.review.post(f'/api/reports/{rid}/send_back', json={'note': ''}).status_code == 400
    desk.review.post(f'/api/reports/{rid}/send_back', json={'note': '张样例的血小板再看一眼'})
    s = desk.sheet(rid)
    assert s['status'] == '复核退回' and '血小板再看一眼' in s['note'] and '张样例' not in s['note']
    assert s['open'], '退回以后，要看的地方要重新看'


@pytest.mark.parametrize('mode,word', [('offline', '连不上'), ('denied', '没有写入权限'), ('broken', '出错了'), ('picky', '不收'), ('lost answer', '迟迟没有答复')])
def test_failed_write_keeps_the_sheet(desk, fake, mode, word):
    rid = desk.to_review()
    fake.mode = mode
    r = desk.review.post(f'/api/reports/{rid}/submit').json()
    assert word in r['text']
    s = desk.sheet(rid)
    assert s['status'] == '写入没成功' and word in s['note'] and len(s['rows']) == 10
    fake.mode = 'ok'
    again = desk.review.post(f'/api/reports/{rid}/submit').json()
    assert again['how'] == ('already' if mode == 'lost answer' else 'written')
    assert fake.count('Observation') == 10 and fake.count('DiagnosticReport') == 1


def test_same_picture_twice(desk):
    assert desk.upload() == desk.upload()
    assert len(desk.entry.get('/api/reports').json()) == 1


def test_without_a_server_the_file_can_still_be_taken_away(tmp_path, fake_reader):
    app = create_app(tmp_path, None, use_model=False, reader=fake_reader, today=lambda: TODAY, wait=True)
    e, r = TestClient(app), TestClient(app)
    e.post('/api/login', json={'who': 'entry'})
    r.post('/api/login', json={'who': 'review'})
    rid = e.post('/api/reports', files={'file': ('a.jpg', picture(), 'image/jpeg')}).json()['id']
    assert r.get(f'/api/reports/{rid}/fhir').status_code == 404
    for row, f in e.get(f'/api/reports/{rid}').json()['open']:
        e.post(f'/api/reports/{rid}/touch', json={'row': row, 'field': f, 'do': 'ok'})
    e.post(f'/api/reports/{rid}/hand_over', json={'same_person': True})
    assert r.post(f'/api/reports/{rid}/submit').json()['how'] == 'file'
    assert r.get(f'/api/reports/{rid}/fhir').json()['resourceType'] == 'Bundle'


# ---------- 谁能做什么 ----------
def calls(rid):
    return {'upload': ('post', '/api/reports', {'files': {'file': ('b.jpg', picture(9), 'image/jpeg')}}), 'view': ('get', f'/api/reports/{rid}', {}),
            'reveal': ('post', f'/api/reports/{rid}/reveal', {'json': {'what': 'name', 'reason': '核对病人身份'}}), 'edit': ('post', f'/api/reports/{rid}/touch', {'json': {'row': 'r1', 'field': 'result', 'do': 'ok'}}),
            'hand_over': ('post', f'/api/reports/{rid}/hand_over', {'json': {'same_person': True}}), 'send_back': ('post', f'/api/reports/{rid}/send_back', {'json': {'note': '再看一眼'}}),
            'submit': ('post', f'/api/reports/{rid}/submit', {}), 'summary': ('get', f'/api/reports/{rid}/summary', {}), 'export': ('get', f'/api/reports/{rid}/fhir', {}),
            'numbers': ('get', '/api/numbers', {}), 'audit': ('get', '/api/audit', {}), 'delete': ('post', '/api/people/none/forget', {'json': {'reason': '病人本人要求'}})}


@pytest.mark.parametrize('action', list(roles.ACTIONS))
def test_each_role_can_only_do_its_own_things(desk, action):
    rid = desk.upload()
    how, path, kw = calls(rid)[action]
    for who, role in (('entry', roles.ENTRY), ('review', roles.REVIEW), ('admin', roles.ADMIN)):
        code = getattr(desk.client(who), how)(path, **kw).status_code
        assert (code == 403) == (not roles.allowed(role, action)), (action, role, code)
    assert getattr(desk.client(), how)(path, **kw).status_code == 401   # 没进门的谁也不行


def test_doors_that_share_a_permission(desk):
    rid = desk.upload()
    assert desk.admin.get('/api/reports').status_code == 403
    assert desk.admin.get(f'/api/reports/{rid}/image').status_code == 403
    assert desk.entry.get('/api/people').status_code == 403
    assert desk.entry.post(f'/api/reports/{rid}/summary').status_code == 403


def test_only_this_computer(desk):
    assert desk.client('entry').get('/api/words', headers={'host': 'evil.example'}).status_code == 400


# ---------- 个人信息 ----------
def test_nothing_shown_by_default_has_personal_data(desk):
    rid = desk.upload()
    for text in (desk.entry.get('/api/reports').text, desk.entry.get(f'/api/reports/{rid}').text):
        assert not [s for s in SECRETS if s in text]
    assert desk.sheet(rid)['patient']['name'] == '张**'


def test_picture_is_covered_until_a_reason_is_given(desk):
    rid = desk.upload()
    img = lambda url: np.asarray(Image.open(io.BytesIO(desk.entry.get(url).content)).convert('L')).astype(int)
    assert (img(f'/api/reports/{rid}/image') < 120).any()        # 遮住的地方是深色块
    assert desk.entry.post(f'/api/reports/{rid}/reveal', json={'what': 'image', 'reason': '看'}).status_code == 400
    url = desk.entry.post(f'/api/reports/{rid}/reveal', json={'what': 'image', 'reason': '核对病人身份'}).json()['image']
    assert (img(url) > 200).all()
    assert (img(url) < 120).any()                                # 钥匙只能用一次


def test_reveal_is_logged_without_the_secret_itself(desk):
    rid = desk.upload()
    r = desk.entry.post(f'/api/reports/{rid}/reveal', json={'what': 'name', 'reason': '核对张样例本人，电话10012345678'})
    assert r.json()['text'] == '张样例'
    log = json.dumps(desk.admin.get('/api/audit').json(), ensure_ascii=False)
    assert '看明文' in log and '核对' in log and not [s for s in SECRETS if s in log]


def test_log_never_holds_personal_data_or_results(desk):
    rid = desk.to_review()
    desk.review.post(f'/api/reports/{rid}/submit')
    rows = json.dumps(desk.store.audit(), ensure_ascii=False)
    assert not [s for s in SECRETS if s in rows]


def test_forget_leaves_nothing_on_disk(desk):
    rid = desk.to_review()
    desk.review.post(f'/api/reports/{rid}/submit')
    raw = lambda: b''.join(p.read_bytes() for p in desk.folder.iterdir())
    assert '张样例'.encode() in raw() and b'0000123456' in raw()
    who = desk.admin.get('/api/people').json()[0]
    assert who['name'] == '张**' and who['sheets'] == 1
    assert desk.admin.post(f"/api/people/{who['key']}/forget", json={'reason': '删'}).status_code == 400
    assert desk.admin.post(f"/api/people/{who['key']}/forget", json={'reason': '病人本人要求'}).json()['deleted'] == 1
    left = raw()
    assert not [s for s in SECRETS if s.encode() in left] and picture()[100:400] not in left
    assert desk.sheet(rid).get('error')
    assert desk.admin.get('/api/audit').json()['good']


# ---------- 操作记录 ----------
def test_audit_notices_every_kind_of_tampering(desk):
    desk.to_review()
    store, db = desk.store, desk.store.db
    good, text = store.verify()
    assert good and re.search(r'共 \d+ 条', text)
    noted = store.last_mark()

    def attempt(sql):
        db.execute('SAVEPOINT s')
        db.execute(sql)
        result = store.verify(noted)[0]
        db.execute('ROLLBACK TO s')
        db.execute('RELEASE s')
        return result
    assert not attempt("UPDATE audit SET detail='别的说法' WHERE seq=2")
    assert not attempt("UPDATE audit SET actor='别人' WHERE seq=3")
    assert not attempt('DELETE FROM audit WHERE seq=2')
    assert not attempt('DELETE FROM audit WHERE seq=(SELECT MAX(seq) FROM audit)')      # 删末尾：和抄在别处的指纹对不上
    assert store.verify(noted)[0]
    db.execute('DELETE FROM audit WHERE seq=(SELECT MAX(seq) FROM audit)')
    assert store.verify()[0], '只看链条本身，删掉末尾是看不出来的，所以要抄指纹'


# ---------- 抽查和每周数字 ----------
def test_spot_checks_estimate_silent_errors(desk):
    rid = desk.upload()
    s = desk.sheet(rid)
    spots = [r['id'] for r in s['rows'] if 'spot' in r['fields']['result']['why']]
    assert len(spots) == 2
    desk.entry.post(f'/api/reports/{rid}/touch', json={'row': spots[0], 'field': 'result', 'do': 'edit', 'value': '7.77'})
    n = desk.admin.get('/api/numbers').json()
    assert (n['sheets'], n['spot_checked'], n['spot_wrong']) == (1, 2, 1)
    assert n['edited_without_warning'] == 1


def test_a_bad_picture_does_not_block_the_queue(tmp_path):
    def explode(*a):
        raise MemoryError
    app = create_app(tmp_path, None, reader=explode, wait=True)
    c = TestClient(app)
    c.post('/api/login', json={'who': 'entry'})
    rid = c.post('/api/reports', files={'file': ('a.jpg', picture(), 'image/jpeg')}).json()['id']
    s = c.get(f'/api/reports/{rid}').json()
    assert s['status'] == '读不了' and '手工录' in s['advice'][0]
    assert c.post('/api/reports', files={'file': ('a.txt', b'hello', 'text/plain')}).status_code == 415


def test_an_unexpected_failure_does_not_stop_the_line(tmp_path, fake_reader):
    """识别之后存盘时出错：这一张转人工，下一张照常。"""
    app = create_app(tmp_path, None, use_model=False, reader=fake_reader, today=lambda: TODAY, wait=True)
    flow, good, broken = app.state.flow, app.state.flow.store.set_patient, []

    def fail_once(*a):
        if not broken:
            broken.append(1)
            raise OSError('disk')
        return good(*a)
    flow.store.set_patient = fail_once
    c = TestClient(app)
    c.post('/api/login', json={'who': 'entry'})
    send = lambda shade: c.post('/api/reports', files={'file': ('a.jpg', picture(shade), 'image/jpeg')}).json()['id']
    a, b = send(200), send(100)
    assert c.get(f'/api/reports/{a}').json()['status'] == '读不了' and c.get(f'/api/reports/{b}').json()['status'] == '待录入核对'


def test_unreadable_photo_goes_straight_to_a_person(tmp_path):
    from conftest import evidence, sheet_tokens

    from intake import pipeline

    def read(data, today, use_model):
        rep = pipeline.from_evidence(evidence([{**t, 'score': .5} for t in sheet_tokens()]), TODAY)
        rep['advice'] = pipeline.advice(rep)
        return rep, None, None
    app = create_app(tmp_path, None, reader=read, wait=True)
    c = TestClient(app)
    c.post('/api/login', json={'who': 'entry'})
    rid = c.post('/api/reports', files={'file': ('a.jpg', picture(), 'image/jpeg')}).json()['id']
    s = c.get(f'/api/reports/{rid}').json()
    assert s['status'] == '读不了' and s['rows'] == [] and '重拍' in s['advice'][0]
    assert c.get(f'/api/reports/{rid}/image').status_code == 409     # 还不知道姓名在哪，默认不给看图
    c.post('/api/login', json={'who': 'admin'})
    n = c.get('/api/numbers').json()
    assert n['unreadable'] == 1 and n['sheets'] == 0
    c.post('/api/login', json={'who': 'entry'})
    # 网页按同一种样子取用：少一项，网页就会停在"正在识别"不动（真出过这个错）
    assert s['open'] == s['order'] == s['gaps'] == [] and s['dates'] == {} and s['patient'] == {}


def test_every_sheet_looks_the_same_to_the_page(desk):
    from intake.workflow import view
    row = desk.store.get(desk.upload())
    full = set(view(row, {}))
    for data in ({}, {'error': 'refused', 'advice': ['请重拍']}):
        assert set(view({**row, 'data': data}, {})) == full


def test_missing_row_can_be_added(desk):
    rid = desk.upload()
    touch = lambda **b: desk.entry.post(f'/api/reports/{rid}/touch', json=b).json()
    new = touch(do='add_row')['rows'][-1]['id']
    for field, value in (('item', 'MPV'), ('result', '9.6'), ('unit', 'fL'), ('ref', '7.0-11.0')):
        s = touch(row=new, field=field, do='edit', value=value)
    assert not [o for o in s['open'] if o[0] == new]
    assert s['rows'][-1]['level'] == 'N'
    touch(row=new, do='drop_row')
    assert len(desk.sheet(rid)['rows']) == 10


def test_patient_details_can_be_corrected(desk, fake):
    """姓名读错了要能改；改的内容不进操作记录；写进系统的是改后的。"""
    rid = desk.upload()
    touch = lambda **b: desk.entry.post(f'/api/reports/{rid}/touch', json={'row': 'patient', 'do': 'edit', **b})
    assert touch(field='name', value='张').status_code == 400
    assert touch(field='sex', value='不详').status_code == 400
    s = touch(field='name', value='章样例').json()
    assert s['patient']['name'] == '章**' and '章样例' not in json.dumps(s, ensure_ascii=False)
    log = json.dumps(desk.store.audit(), ensure_ascii=False)
    assert '改病人信息' in log and '章样例' not in log
    desk.look_all(rid)
    desk.entry.post(f'/api/reports/{rid}/hand_over', json={'same_person': True})
    desk.review.post(f'/api/reports/{rid}/submit')
    assert [r['name'][0]['text'] for r in fake.store.values() if r['resourceType'] == 'Patient'] == ['章样例']


def test_sheet_without_a_name_cannot_slip_through(desk):
    rid = desk.upload()
    d = desk.store.get(rid)['data']
    d['patient']['name'] = {'why': ['who_missing'], 'poly': None, 'seen': None}
    desk.store.save(rid, data=d)
    desk.store.set_patient(rid, '某医院', {})
    assert ['patient', 'name'] in desk.sheet(rid)['open']
    assert desk.entry.post(f'/api/reports/{rid}/touch', json={'row': 'patient', 'field': 'name', 'do': 'ok'}).status_code == 400
    s = desk.entry.post(f'/api/reports/{rid}/touch', json={'row': 'patient', 'field': 'name', 'do': 'edit', 'value': '王演示'}).json()
    assert ['patient', 'name'] not in s['open']


def test_missing_name_is_an_open_item_from_the_start(tmp_path):
    from conftest import evidence, sheet_tokens

    from intake import pipeline

    def read(data, today, use_model):
        rep = pipeline.from_evidence(evidence([t for t in sheet_tokens() if '姓名' not in t['text']]), TODAY)
        rep['advice'] = []
        pipeline.place(rep, np.eye(3), 1400, 1200)
        return rep, None, None
    app = create_app(tmp_path, None, reader=read, today=lambda: TODAY, wait=True)
    c = TestClient(app)
    c.post('/api/login', json={'who': 'entry'})
    rid = c.post('/api/reports', files={'file': ('a.jpg', picture(), 'image/jpeg')}).json()['id']
    assert ['patient', 'name'] in c.get(f'/api/reports/{rid}').json()['open']


def test_two_unnamed_patients_are_not_mixed_up(desk):
    """两张单子都没读出是谁，不能并成一个人；改了一张的姓名，另一张不能跟着变。"""
    a, b = desk.upload(), desk.upload(shade=90)
    for rid in (a, b):
        desk.store.set_patient(rid, '示例市虚构第一人民医院', {})
    assert len(desk.store.people()) == 2
    for rid in (a, b):
        desk.store.set_patient(rid, '示例市虚构第一人民医院', {'name': '张样例', 'id': '0000123456'})
    assert len(desk.store.people()) == 1            # 同一家医院同一个号码，才算同一个人
    desk.store.set_patient(b, '示例市虚构第一人民医院', {'name': '李测试', 'id': '0000123456'})
    assert desk.store.who(a)['name'] == '张样例'


def test_hospital_name_can_be_corrected(desk, fake):
    rid = desk.upload()
    s = desk.entry.post(f'/api/reports/{rid}/touch', json={'row': 'date', 'field': 'hospital', 'do': 'edit', 'value': '样张市虚构中心医院'})
    assert s.status_code == 200 and s.json()['hospital'] == '样张市虚构中心医院'


def test_timestamps_have_a_zone(desk):
    desk.upload()
    assert datetime.datetime.fromisoformat(desk.store.audit()[0]['at']).tzinfo
