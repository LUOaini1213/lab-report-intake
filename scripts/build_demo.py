"""做演示网页 docs/demo.html：一个文件，双击就能开，不联网。

界面和真应用是同一份代码；识别结果来自存好的证据（考试卷里的几张，外加一张手抖拍糊、被拒读的），提交、摘要、FHIR 文件由真程序走一遍流程录下来。
"""
import base64
import json
import pathlib
import sys
import tempfile

import cv2

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from evaluate import score  # noqa: E402
from evaluate.run import TODAY, Answers, load_evidence  # noqa: E402
from intake import imaging, pipeline, privacy, roles  # noqa: E402
from intake.app import create_app  # noqa: E402


def paper_of(name):
    return name.rsplit('_', 1)[0]


def recorded_reader(picks):
    """按图片指纹找到存好的证据，后面的步骤都和真应用一样。"""
    by_sha = {score.truth(paper_of(n))[n]['sha256']: n for n in picks}

    def read(data, today, use_model):
        import hashlib
        name = by_sha[hashlib.sha256(data).hexdigest()]
        ev = load_evidence(paper_of(name), name)
        img = imaging.load(data)
        rep = pipeline.from_evidence(ev, TODAY, Answers(paper_of(name)))
        rep['advice'] = pipeline.advice(rep)
        pipeline.place(rep, ev['H'], img.shape[1], img.shape[0])
        rep['seconds'] = ev['seconds']
        return rep, ev, img
    return read


def record(picks):
    """picks: [图名]。真的走一遍：上传、按标准答案改、交给复核、提交、出摘要。拒读的那种到"请重拍"为止。"""
    sys.path.insert(0, str(ROOT / 'tests'))
    from fake_fhir import FakeServer

    from intake.server import Server
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = create_app(tmp, Server('http://fhir.test/fhir', client=FakeServer().client()), use_model=True, reader=recorded_reader(picks), today=lambda: TODAY, spot_seed=5, wait=True)
        entry, review = TestClient(app), TestClient(app)
        entry.post('/api/login', json={'who': 'entry'})
        review.post('/api/login', json={'who': 'review'})
        sheets, images, done = [], {}, {}
        for name in picks:
            t = score.truth(paper_of(name))[name]
            data = (ROOT / 'data' / paper_of(name) / 'img' / f'{name}.jpg').read_bytes()
            rid = entry.post('/api/reports', files={'file': (name + '.jpg', data, 'image/jpeg')}).json()['id']
            view = entry.get(f'/api/reports/{rid}').json()
            view['id'] = name
            view['created_at'] = f'2026-12-24T{9 + len(sheets):02d}:1{len(sheets)}:00+08:00'
            sheets.append(view)
            if not view['rows']:
                assert view['status'] == '读不了', view
                continue
            shown = cv2.imdecode(__import__('numpy').frombuffer(entry.get(f'/api/reports/{rid}/image').content, 'uint8'), 1)
            s = min(1.0, 1150 / shown.shape[1])
            shown = cv2.resize(shown, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            images[name] = 'data:image/jpeg;base64,' + base64.b64encode(cv2.imencode('.jpg', shown, [cv2.IMWRITE_JPEG_QUALITY, 68])[1].tobytes()).decode()
            # 照标准答案把每一处处理掉
            right = {r['code']: r for r in t['rows']}
            touch = lambda **b: entry.post(f'/api/reports/{rid}/touch', json=b)
            for _ in range(4):
                now = entry.get(f'/api/reports/{rid}').json()
                if not now['open']:
                    break
                for row, field in now['open']:
                    if row == 'gap':
                        touch(gap=field, do='ok')
                        continue
                    if row == 'date':
                        touch(row=row, field=field, do='edit', value=t['dates'][field])
                        continue
                    want = right.get(next(r['code'] for r in now['rows'] if r['id'] == row))
                    if want is None or field == 'item':
                        touch(row=row, field=field, do='ok')
                        continue
                    value = {'result': want['result'], 'unit': want['unit'] or '（无）', 'ref': f"{want['low']}-{want['high']}" if want['low'] and want['high'] else '<' + want['high'] if want['high'] else '>' + want['low']}[field]
                    touch(row=row, field=field, do='edit', value=value)
                    touch(row=row, field=field, do='ok')
            r = entry.post(f'/api/reports/{rid}/hand_over', json={'same_person': True})
            assert r.status_code == 200, (name, r.text)
            sent = review.post(f'/api/reports/{rid}/submit').json()
            assert sent['how'] == 'written', sent
            text = review.get(f'/api/reports/{rid}/summary').json()
            fhir = review.get(f'/api/reports/{rid}/fhir').text
            for k in ('name', 'id', 'phone'):   # 网页是要公开放的：导出的文件里也换成打过码的
                if t['patient'].get(k):
                    fhir = fhir.replace(t['patient'][k], privacy.mask(k, t['patient'][k]))
            done[name] = {'compared': sent['compared'], 'summary': {'zh': text['zh'], 'en': text['en']}, 'fhir': fhir, 'values': {r['code']: r['result'] for r in t['rows']}}
        words = entry.get('/api/words').json()
        app.state.store.db.close()
    return {'sheets': sheets, 'images': images, 'recorded': done, 'words': words, 'can': {r: [a for a in roles.ACTIONS if roles.allowed(r, a)] for r in roles.ROLES}, 'mark': '（演示，没有真的指纹）'}


def build(demo):
    static = ROOT / 'intake/static'
    page = (static / 'index.html').read_text(encoding='utf-8')
    css, app, mock = ((static / f).read_text(encoding='utf-8') for f in ('app.css', 'app.js', 'demo.js'))
    data = json.dumps(demo, ensure_ascii=False).replace('</', '<\\/')
    page = page.replace('<link rel="stylesheet" href="/app.css">', f'<style>\n{css}</style>')
    page = page.replace('<script src="/app.js"></script>', f'<script>const DEMO = {data};</script>\n<script>\n{mock}</script>\n<script>\n{app}</script>')
    page = page.replace('<title>外院检验单录入台</title>', '<title>外院检验单录入台（演示，结果是录好的）</title>')
    out = ROOT / 'docs/demo.html'
    out.write_text(page, encoding='utf-8', newline='\n')
    return out


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    out = build(record(json.loads((ROOT / 'scripts/demo_picks.json').read_text(encoding='utf-8'))))
    print(out, round(out.stat().st_size / 1024), 'KB')
