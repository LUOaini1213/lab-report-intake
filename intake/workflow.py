"""录入单从上传到写入，中间每一步能做什么、不能做什么。网页接口和测试都调这里。

规矩：
- 标了"要人看"的地方，一处没处理完，录入的人就交不出去。
- 复核的人不改数，有错就退回。同一张单子，录入和复核不能是同一个人。
- 没提交成功的单子一直留在本机，状态写明原因。
"""
import datetime
import random
import re
import uuid

from . import checks, fhir, names, parse, pipeline, privacy, report, roles, server, summary

SPOT_CHECKS = 2   # 每张随机抽两处"没提醒"的结果也让人看，用来估计悄悄读错有多少
checks.WHY['spot'] = '随机抽查：机器觉得没问题，请也对一眼'
checks.WHY['human'] = '人工补的一行'
checks.WHY['who_missing'] = '没读到姓名，请看原图补上'
checks.WHY['hospital'] = '院名没认准，请对着原图看一眼'
PATIENT = ('name', 'sex', 'age', 'id', 'phone')
FIELD_NAME = {'item': '项目', 'result': '结果', 'unit': '单位', 'ref': '参考范围', 'sampled': '采样时间', 'reported': '报告时间', 'hospital': '医院名'}


class No(Exception):
    """不让做。code 是网页状态码。"""

    def __init__(self, text, code=400):
        super().__init__(text)
        self.code = code


def need(user, action):
    if not roles.allowed(user['role'], action):
        raise No(f"「{user['role']}」不能做这件事：{roles.ACTIONS[action][0]}", 403)


class Workflow:
    def __init__(self, store, fhir_server=None, use_model=True, reader=None, today=None, spot_seed=None):
        self.store, self.server, self.use_model = store, fhir_server, use_model
        self.reader = reader or pipeline.read_sheet
        self.today = today or datetime.date.today
        self.rng = random.Random(spot_seed)

    # ---- 上传和识别 ----
    def upload(self, user, image):
        need(user, 'upload')
        rid = uuid.uuid4().hex[:10]
        rid, fresh = self.store.add(rid, image, user['name'])
        self.store.log(user['name'], user['role'], '上传' if fresh else '重复上传同一张图', rid)
        return rid, fresh

    def read(self, rid):
        """识别一张刚上传的图。出错也要给出说法，转人工。"""
        row = self.store.get(rid)
        try:
            rep, ev, img = self.reader(row['image'], self.today(), self.use_model)
        except Exception as e:  # noqa: BLE001 图坏了、内存不够都算：不让一张坏图卡住别的
            self.store.save(rid, status='读不了', data={'error': type(e).__name__, 'advice': ['这张图读不了，请重拍，或者手工录。']})
            self.store.log('程序', '-', '识别失败', rid, type(e).__name__)
            return
        if not rep['rows']:   # 拒读或没有表格：不给半截的表，转人工
            self.store.save(rid, status='读不了', data={'error': 'refused' if rep['refused'] else 'no table', 'advice': rep['advice']})
            self.store.log('程序', '-', '读不了，转人工', rid, '太糊' if rep['refused'] else '没有表格')
            return
        who = {k: f['value'] for k, f in rep['patient'].items()}
        data = {
            'rows': rep['rows'], 'dates': rep['dates'], 'gaps': [{'poly': g['poly'], 'seen': None} for g in rep['gaps']],
            'pii': [{'type': p['type'], 'poly': p['poly']} for p in rep['pii']],
            # 病人信息只存"要不要看、在图上哪里"，内容在另一张表里
            'patient': {k: {'why': list(f['why']), 'poly': f['poly'], 'seen': None} for k, f in rep['patient'].items()},
            'prints_arrows': rep['prints_arrows'], 'hospital': rep['hospital'], 'kind': rep['kind'], 'advice': rep['advice'],
            'seconds': rep.get('seconds'), 'asked_model': rep['asked'], 'edits': [], 'spots': []}
        for r in data['rows']:
            for f in r['fields'].values():
                f.pop('box', None)
                f.pop('again', None)
        for f in data['dates'].values():
            f.pop('box', None)
        quiet = [r for r in data['rows'] if not r['fields']['result']['why'] and r['fields']['result']['value'] is not None]
        for r in self.rng.sample(quiet, min(SPOT_CHECKS, len(quiet))):
            r['fields']['result']['why'].append('spot')
            data['spots'].append(r['id'])
        if not who.get('name'):
            data['patient']['name'] = {'why': ['who_missing'], 'poly': None, 'seen': None}
        if not rep['hospital']:
            data['dates']['hospital'] = {'text': '', 'value': None, 'why': ['hospital'], 'poly': None}
        self.store.set_patient(rid, rep['hospital'], who)
        self.store.save(rid, status='待录入核对', data=data)
        self.store.log('程序', '-', '识别完成', rid, f"{len(data['rows'])} 行，{len(open_items(data))} 处要人看，{rep.get('seconds')} 秒")

    # ---- 录入：改和确认 ----
    def _open(self, user, rid, action, *status):
        need(user, action)
        row = self.store.get(rid)
        if not row:
            raise No('没有这张单子', 404)
        if status and row['status'] not in status:
            raise No(f"这张单子现在是「{row['status']}」，不能做这一步", 409)
        return row

    def touch(self, user, rid, what):
        """处理一处：{'row','field','do':'ok'|'edit','value'}，或漏行提醒 {'gap':0,'do':'ok'}，或 {'do':'add_row'|'drop_row'}。
        row 是行号；日期和院名用 'date'，病人信息用 'patient'。"""
        with self.store.lock:   # 读出来、改、存回去，中间不让别的请求插进来
            return self._touch(user, rid, what)

    def _touch(self, user, rid, what):
        row = self._open(user, rid, 'edit', '待录入核对', '复核退回')
        d, do, me = row['data'], what.get('do'), user['name']
        if what.get('row') == 'patient':
            self._touch_patient(user, rid, d, what)
        elif 'gap' in what:
            d['gaps'][int(what['gap'])]['seen'] = me
        elif do == 'add_row':
            n = 1 + max([int(r['id'][1:]) for r in d['rows']] or [0])
            d['rows'].append({'id': f'r{n}', 'block': 0, 'y': 1e6, 'code': None, 'flag': '', 'level': None,
                              'fields': {k: {'text': '', 'value': None, 'score': 0.0, 'why': ['human'], 'poly': None} for k in ('item', 'result', 'unit', 'ref')}})
        elif do == 'drop_row':
            r = self._row(d, what['row'])
            d['rows'].remove(r)
            d['edits'].append({'row': r['id'], 'field': 'row', 'spot': False, 'warned': True})
            self.store.log(me, user['role'], '删掉一行', rid, f"第 {r['id'][1:]} 行")
        else:
            box = d['dates'] if what['row'] == 'date' else self._row(d, what['row'])['fields']
            if what['field'] == 'hospital':
                box.setdefault('hospital', {'text': d['hospital'] or '', 'value': d['hospital'] or None, 'why': [], 'poly': None})
            f = box[what['field']]
            if do == 'ok':
                if f['value'] is None and what['field'] != 'ref':
                    raise No('这一格还是空的，请填上再确认')
                f['seen'] = me
            elif do == 'edit':
                before = shown(what['field'], f)
                self._set(d, what, f)
                if shown(what['field'], f) != before:
                    d['edits'].append({'row': what['row'], 'field': what['field'], 'spot': 'spot' in f['why'], 'warned': bool([w for w in f['why'] if w != 'spot'])})
                    place = '' if what['row'] == 'date' else f"第 {what['row'][1:]} 行的"
                    self.store.log(me, user['role'], '改字段', rid, place + FIELD_NAME[what['field']])
                f['edited'], f['why'], f['seen'] = True, [], None
                self._recheck(d)
                if not f['why']:
                    f['seen'] = me   # 改成的数经得起检查，就算处理过；经不起的，要再点一次"没错"
            else:
                raise No('不认识的操作')
        self.store.save(rid, data=d)
        return d

    def _touch_patient(self, user, rid, d, what):
        """改病人信息。明文只进病人表，操作记录里只写改了哪一项。"""
        k, who = what.get('field'), self.store.who(rid)
        if k not in PATIENT:
            raise No('不认识的内容')
        f = d['patient'].setdefault(k, {'why': [], 'poly': None, 'seen': None})
        if what.get('do') == 'edit':
            text = str(what.get('value', '')).strip()
            good = {'name': r'[\w·.\- ]{2,30}', 'sex': '[男女]', 'age': r'\d{1,3}(岁|月|天)?', 'id': r'[0-9A-Za-z\-]{4,24}', 'phone': r'[\d\-]{7,15}'}[k]
            if not re.fullmatch(good, text):
                raise No({'name': '请写病人的姓名', 'sex': '性别请写男或女', 'age': '年龄请写成 45岁', 'id': '号码请写数字或字母', 'phone': '电话请写数字'}[k])
            if text != who.get(k):
                self.store.set_patient(rid, d.get('hospital'), {**who, k: text})
                self.store.log(user['name'], user['role'], '改病人信息', rid, {'name': '姓名', 'sex': '性别', 'age': '年龄', 'id': '号码', 'phone': '电话'}[k])
                f['edited'] = True
        elif not who.get(k):
            raise No('这一项还是空的，请填上再确认')
        f['seen'] = user['name']

    @staticmethod
    def _row(d, rid):
        for r in d['rows']:
            if r['id'] == rid:
                return r
        raise No('没有这一行', 404)

    def _set(self, d, what, f):
        text, field = str(what.get('value', '')).strip(), what['field']
        if field == 'hospital':
            if len(text) < 3:
                raise No('请写出单子上的医院名')
            f['value'] = d['hospital'] = text
        elif what['row'] == 'date':
            got = parse.date(text)
            if not got:
                raise No('日期请写成 2026-11-04 07:34 这样')
            f['value'] = got[0]
        elif field == 'item':
            if text not in names.BY_CODE:
                raise No('请从列表里选一个项目')
            row = self._row(d, what['row'])
            row['code'] = f['value'] = text
        elif field == 'result':
            got = parse.value(text)
            if not got or not got[2]:
                raise No('结果要写成数字，比如 5.23 或 <0.5')
            f['op'], f['value'] = got[0], got[1]
        elif field == 'unit':
            if text == '（无）':
                text = ''
            unit = '' if text == '' else parse.unit(text)[0]
            if unit is None or unit == '10^?/L':
                raise No('不认识这个单位')
            f['value'] = unit
        elif field == 'ref':
            if not text:
                f.update(low=None, high=None, value='')
            else:
                got = parse.ref_range(text)
                if not got or not got[2]:
                    raise No('参考范围要写成 3.5-9.5 或 <5.2 这样')
                f.update(low=got[0], high=got[1], value=text)
        f['text'] = text

    def _recheck(self, d):
        """人改过以后，把检查重做一遍：人也会敲错。已经确认过、又没有新问题的不再打扰。"""
        every = [f for r in d['rows'] for f in r['fields'].values()] + list(d['dates'].values())
        old = [set(f['why']) for f in every]
        hospital = d['dates'].pop('hospital', None)
        pipeline.clear_checks(d)
        checks.check_all(d, self.today())
        if hospital:
            d['dates']['hospital'] = hospital
        for f, before in zip(every, old):
            f['why'] = list(dict.fromkeys(f['why']))
            if set(f['why']) - before:
                f['seen'] = None

    def hand_over(self, user, rid, same_person):
        row = self._open(user, rid, 'hand_over', '待录入核对', '复核退回')
        d = row['data']
        left = open_items(d)
        if left:
            raise No(f'还有 {len(left)} 处没处理，处理完才能交')
        if not d['rows']:
            raise No('一行结果都没有，不能交')
        for r in d['rows']:
            if not r['code'] or r['fields']['result']['value'] is None or r['fields']['unit']['value'] is None:
                raise No(f"{r['fields']['item']['text'] or r['id']} 这一行没填完")
        if not same_person:
            raise No('请先核对单子上的人就是眼前这位病人，并勾上')
        self.store.save(rid, status='待复核', entered_by=user['name'], entered_at=now(), note=None, data=d)
        self.store.log(user['name'], user['role'], '核对完，交给复核', rid, '已核对病人身份')

    # ---- 复核 ----
    def send_back(self, user, rid, note):
        self._open(user, rid, 'send_back', '待复核', '写入没成功')
        note = privacy.scrub(note.strip(), self._pii(rid))
        if len(note) < 2:
            raise No('请写明哪里不对')
        d = self.store.get(rid)['data']
        for r in d['rows']:
            for f in r['fields'].values():
                f['seen'] = None if f['why'] else f.get('seen')
        self.store.save(rid, status='复核退回', note=note, data=d)
        self.store.log(user['name'], user['role'], '退回', rid, note)

    def submit(self, user, rid):
        """提交：转成 FHIR，检查，写入，读回来核对。没配服务器就只存成文件。"""
        row = self._open(user, rid, 'submit', '待复核', '写入没成功')
        if row['entered_by'] == user['name']:
            raise No('录入和复核不能是同一个人', 403)
        b = fhir.bundle(self.sheet(rid))
        bad = fhir.problems(b)
        if bad:
            self.store.save(rid, status='写入没成功', note='数据格式检查没过：' + '；'.join(bad[:3]))
            self.store.log(user['name'], user['role'], '提交失败', rid, '格式检查没过')
            raise No('数据格式检查没过，已退回人工：' + bad[0], 422)
        self.store.save(rid, fhir=fhir.dumps(b, 1), reviewed_by=user['name'], reviewed_at=now())
        if not self.server:
            self.store.save(rid, status='已存成文件', note='没有配置医院系统，FHIR 文件可以导出')
            self.store.log(user['name'], user['role'], '提交', rid, '存成 FHIR 文件')
            return {'how': 'file', 'text': '没有配置医院系统，已存成 FHIR 文件，可以导出。'}
        try:
            got = self.server.write(b)
        except server.Failed as e:
            self.store.save(rid, status='写入没成功', note=str(e) + (f'（{e.detail}）' if e.detail else ''))
            self.store.log(user['name'], user['role'], '提交失败', rid, e.why)
            return {'how': e.why, 'text': str(e), 'detail': e.detail}
        self.store.save(rid, status='已写入', note=server.TELL[got['how']])
        self.store.log(user['name'], user['role'], '提交', rid, got['how'] + f"，核对 {got['compared']} 个值")
        return {'how': got['how'], 'text': server.TELL[got['how']], 'compared': got['compared']}

    def sheet(self, rid):
        """转 FHIR 要用的内容：都是人确认过的值。"""
        row = self.store.get(rid)
        d = row['data']
        rows = [{'code': r['code'], 'op': r['fields']['result'].get('op', ''), 'value': r['fields']['result']['value'], 'unit': r['fields']['unit']['value'],
                 'low': r['fields']['ref'].get('low'), 'high': r['fields']['ref'].get('high'), 'level': r.get('level'), 'name': names.BY_CODE[r['code']]['zh']} for r in d['rows']]
        return {'hospital': d['hospital'] or '外院（单子上没认出院名）', 'kind': d['kind'], 'patient': self.store.who(rid),
                'dates': {k: d['dates'][k]['value'] for k in ('sampled', 'reported')}, 'rows': rows}

    def summary(self, user, rid, confirm=False):
        """中英文摘要：固定句式，数字都来自确认过的录入单。确认后只在本机记一笔，不真的发消息。"""
        row = self._open(user, rid, 'summary', '已写入', '已存成文件')
        zh, en = summary.write(self.sheet(rid))
        state = row['summary'] or '草稿'
        if confirm and state == '草稿':
            state = '已确认，可以发出'
            self.store.save(rid, summary=state)
            self.store.log(user['name'], user['role'], '确认摘要可以发出', rid)
        return {'zh': zh, 'en': en, 'state': state}

    # ---- 个人信息 ----
    def _pii(self, rid):
        who = self.store.who(rid)
        return [{'type': k, 'text': who[k]} for k in ('name', 'id', 'phone') if who.get(k)]

    def reveal(self, user, rid, what, reason):
        self._open(user, rid, 'reveal')
        if what not in ('name', 'id', 'phone', 'image'):
            raise No('不认识的内容')
        reason = privacy.scrub((reason or '').strip(), self._pii(rid))
        if len(reason) < 4:
            raise No('请写明为什么要看，至少四个字')
        self.store.log(user['name'], user['role'], '看明文', rid, f"{ {'name': '姓名', 'id': '证件号', 'phone': '电话', 'image': '原图'}[what] }；原因：{reason}")
        return None if what == 'image' else self.store.who(rid).get(what)

    def forget(self, user, key, reason):
        need(user, 'delete')
        if len((reason or '').strip()) < 4:
            raise No('请写明为什么删，至少四个字')
        n = self.store.forget(key)
        if n is None:
            raise No('没有这个人', 404)
        self.store.log(user['name'], user['role'], '按人删除', key, f'删掉 {n} 张单子；原因：{privacy.scrub(reason.strip())}')
        return n

    # ---- 每周数字 ----
    def numbers(self, user, days=7):
        need(user, 'numbers')
        since = (datetime.datetime.now().astimezone() - datetime.timedelta(days=days)).isoformat()
        rows = [r for r in self.store.listing() if r['created_at'] >= since and r['data'].get('rows')]
        fields = sum(4 * len(r['data']['rows']) + 2 for r in rows)
        looks = sum(sum(bool([w for w in f['why'] if w != 'spot']) for x in r['data']['rows'] for f in x['fields'].values()) for r in rows)
        spots = sum(len(r['data'].get('spots', [])) for r in rows)
        edits = [e for r in rows for e in r['data'].get('edits', [])]
        waits = sorted((datetime.datetime.fromisoformat(r['reviewed_at']) - datetime.datetime.fromisoformat(r['created_at'])).total_seconds() / 60 for r in rows if r['reviewed_at'])
        return {'days': days, 'sheets': len(rows), 'fields': fields, 'look_share': round(looks / fields, 3) if fields else None,
                'spot_checked': spots, 'spot_wrong': sum(e['spot'] for e in edits), 'edits': len(edits),
                'edited_without_warning': sum(not e['warned'] for e in edits), 'median_minutes': round(waits[len(waits) // 2], 1) if waits else None,
                'write_failed': sum(r['status'] == '写入没成功' for r in rows)}


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def shown(field, f):
    return [f.get('low'), f.get('high')] if field == 'ref' else (f.get('op') or '') + (f['value'] or '') if field == 'result' else f['value']


def open_items(d):
    """还没处理的地方。"""
    out = [[r['id'], k] for r in d.get('rows', []) for k, f in r['fields'].items() if f['why'] and not f.get('seen')]
    out += [['date', k] for k, f in d.get('dates', {}).items() if f['why'] and not f.get('seen')]
    out += [['patient', k] for k, f in d.get('patient', {}).items() if f['why'] and not f.get('seen')]
    out += [['gap', i] for i, g in enumerate(d.get('gaps', [])) if not g['seen']]
    return out


def view(store_row, who):
    """给网页看的内容：个人信息一律打码。"""
    d = store_row['data']
    masked = {k: privacy.mask(k, v) for k, v in who.items() if v}
    if not d.get('rows') and d.get('error'):
        return {'id': store_row['id'], 'status': store_row['status'], 'advice': d['advice'], 'rows': [], 'patient': {}}
    order = [r['id'] for r in report.in_reading_order(d)] if d.get('rows') else []
    return {'id': store_row['id'], 'status': store_row['status'], 'created_by': store_row['created_by'], 'entered_by': store_row['entered_by'], 'reviewed_by': store_row['reviewed_by'],
            'note': store_row['note'], 'patient': masked, 'patient_fields': d.get('patient', {}), 'hospital': d.get('hospital'), 'kind': d.get('kind'), 'advice': d.get('advice', []),
            'rows': d.get('rows', []), 'dates': d.get('dates', {}), 'gaps': d.get('gaps', []), 'order': order, 'open': open_items(d), 'seconds': d.get('seconds'), 'asked_model': d.get('asked_model', 0)}
