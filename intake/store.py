"""数据只存在本机的一个 SQLite 文件里。

- 个人信息单独一张表，和检验结果分开；按人删除时，图片、结果、个人信息一起删，磁盘上也擦掉。
- 每个动作记一条操作记录，前后相连：每条都带上一条的指纹，用本机密钥算出自己的指纹。
  改、删、插任何一条，后面就全对不上。只删掉最后几条，靠"抄在别处的末尾指纹"能查出来。
"""
import datetime
import hashlib
import hmac
import json
import pathlib
import secrets
import sqlite3
import threading

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (key TEXT PRIMARY KEY, name TEXT, sex TEXT, age TEXT, id_no TEXT, phone TEXT);
CREATE TABLE IF NOT EXISTS reports (
  id TEXT PRIMARY KEY, person TEXT REFERENCES people(key), status TEXT NOT NULL, created_at TEXT, created_by TEXT,
  entered_by TEXT, entered_at TEXT, reviewed_by TEXT, reviewed_at TEXT, image BLOB, image_sha TEXT, data TEXT, fhir TEXT, note TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY, at TEXT, actor TEXT, role TEXT, action TEXT, target TEXT, detail TEXT, prev TEXT, mark TEXT);
"""


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


class Store:
    def __init__(self, folder):
        self.folder = pathlib.Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / 'intake.sqlite3'
        keyfile = self.folder / 'audit.key'
        if not keyfile.exists():
            keyfile.write_text(secrets.token_hex(32))
        self.secret = keyfile.read_text().strip().encode()
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA secure_delete=ON')
        self.db.execute('PRAGMA journal_mode=DELETE')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript(SCHEMA)

    # ---- 检验单 ----
    def add(self, rid, image, actor):
        sha = hashlib.sha256(image).hexdigest()
        with self.lock:
            same = self.db.execute('SELECT id FROM reports WHERE image_sha=?', (sha,)).fetchone()
            if same:
                return same['id'], False
            self.db.execute('INSERT INTO reports(id,status,created_at,created_by,image,image_sha,data) VALUES(?,?,?,?,?,?,?)',
                            (rid, '识别中', now(), actor, image, sha, '{}'))
        return rid, True

    def person(self, hospital, patient):
        """同一家医院的同一个号码算同一个人；没有号码就用姓名加电话。键里不含明文。"""
        raw = '|'.join([hospital or '', patient.get('id') or (patient.get('name') or '') + (patient.get('phone') or '')])
        key = hmac.new(self.secret, raw.encode(), hashlib.sha256).hexdigest()[:16]
        with self.lock:
            self.db.execute('INSERT INTO people VALUES(?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET name=excluded.name, sex=excluded.sex, age=excluded.age, id_no=excluded.id_no, phone=excluded.phone',
                            (key, patient.get('name'), patient.get('sex'), patient.get('age'), patient.get('id'), patient.get('phone')))
        return key

    def save(self, rid, **cols):
        cols = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in cols.items()}
        with self.lock:
            self.db.execute(f"UPDATE reports SET {', '.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), rid))

    def get(self, rid):
        with self.lock:
            r = self.db.execute('SELECT * FROM reports WHERE id=?', (rid,)).fetchone()
        return dict(r) | {'data': json.loads(r['data'])} if r else None

    def listing(self):
        with self.lock:
            rows = self.db.execute('SELECT r.id, r.status, r.created_at, r.created_by, r.entered_by, r.reviewed_by, r.reviewed_at, r.data, r.note, p.name FROM reports r LEFT JOIN people p ON p.key=r.person ORDER BY r.created_at DESC, r.rowid DESC').fetchall()
        return [dict(r) | {'data': json.loads(r['data'])} for r in rows]

    def who(self, key):
        with self.lock:
            r = self.db.execute('SELECT * FROM people WHERE key=?', (key,)).fetchone()
        return {'name': r['name'], 'sex': r['sex'], 'age': r['age'], 'id': r['id_no'], 'phone': r['phone']} if r else {}

    def people(self):
        with self.lock:
            return [dict(r) for r in self.db.execute('SELECT p.key, p.name, p.id_no, COUNT(r.id) n FROM people p LEFT JOIN reports r ON r.person=p.key GROUP BY p.key ORDER BY p.rowid')]

    def forget(self, key):
        """按人删除：个人信息、图片、识别结果、存着的 FHIR 文件全删，然后把空出来的磁盘页擦掉。操作记录留下，里面没有个人信息。"""
        with self.lock:
            n = self.db.execute('DELETE FROM reports WHERE person=?', (key,)).rowcount
            gone = self.db.execute('DELETE FROM people WHERE key=?', (key,)).rowcount
            self.db.execute('VACUUM')
        return n if gone else None

    # ---- 操作记录 ----
    def _mark(self, row, prev):
        text = json.dumps([row[k] for k in ('seq', 'at', 'actor', 'role', 'action', 'target', 'detail')] + [prev], ensure_ascii=False)
        return hmac.new(self.secret, text.encode(), hashlib.sha256).hexdigest()

    def log(self, actor, role, action, target='', detail=''):
        with self.lock:
            last = self.db.execute('SELECT seq, mark FROM audit ORDER BY seq DESC LIMIT 1').fetchone()
            prev = last['mark'] if last else 'start'
            row = {'seq': (last['seq'] if last else 0) + 1, 'at': now(), 'actor': actor, 'role': role, 'action': action, 'target': target, 'detail': detail}
            self.db.execute('INSERT INTO audit VALUES(?,?,?,?,?,?,?,?,?)', (*row.values(), prev, self._mark(row, prev)))

    def audit(self, limit=200):
        with self.lock:
            return [dict(r) for r in self.db.execute('SELECT * FROM audit ORDER BY seq DESC LIMIT ?', (limit,))]

    def verify(self, noted=None):
        """从头验一遍。noted 是以前抄在别处的 (第几条, 指纹)，用来发现末尾被删。返回 (是否完好, 说明)。"""
        prev, n = 'start', 0
        with self.lock:
            rows = [dict(r) for r in self.db.execute('SELECT * FROM audit ORDER BY seq')]
        for r in rows:
            n += 1
            if r['seq'] != n:
                return False, f'第 {n} 条不见了'
            if r['prev'] != prev or not hmac.compare_digest(r['mark'], self._mark(r, prev)):
                return False, f'第 {n} 条被改过，或者它前面少了记录'
            prev = r['mark']
        if noted:
            seq, mark = noted
            if seq > n or rows[seq - 1]['mark'] != mark:
                return False, f'抄下来的第 {seq} 条对不上：末尾的记录被删过或重写过'
        return True, f'共 {n} 条，前后都对得上'

    def last_mark(self):
        r = self.db.execute('SELECT seq, mark FROM audit ORDER BY seq DESC LIMIT 1').fetchone()
        return (r['seq'], r['mark']) if r else (0, 'start')
