"""网页接口。只监听本机，数据只进本机的 SQLite。

演示用的三个账号没有密码，点一下就能换角色；真上线要接医院的统一登录（见 docs/rollout.md）。
"""
import pathlib
import queue
import secrets
import threading

from fastapi import Body, FastAPI, File, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import imaging, names, parse, privacy, roles
from .checks import WHY
from .store import Store
from .workflow import No, Workflow, need, view

HERE = pathlib.Path(__file__).parent
USERS = {'entry': {'name': '录入员甲', 'role': roles.ENTRY}, 'review': {'name': '复核员乙', 'role': roles.REVIEW}, 'admin': {'name': '管理员丙', 'role': roles.ADMIN}}
MAX_BYTES = 15 * 1024 * 1024


def create_app(folder, fhir_server=None, use_model=True, reader=None, today=None, spot_seed=None, wait=False):
    app = FastAPI(title='外院检验单录入台', docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', 'testserver'])
    store = Store(folder)
    flow = Workflow(store, fhir_server, use_model, reader, today, spot_seed)
    app.state.flow, app.state.store = flow, store
    sessions, once = {}, {}
    todo = queue.Queue()

    def worker():
        while True:
            rid = todo.get()
            try:
                flow.read(rid)
            except Exception as e:  # noqa: BLE001 磁盘一时写不进去之类：这张转人工，后面的照常读，不能让整条线停下来
                try:
                    store.save(rid, status='读不了', data={'error': type(e).__name__, 'advice': ['程序出了错，这张请重传或者手工录。']})
                except Exception:  # noqa: BLE001
                    pass
            finally:
                todo.task_done()

    threading.Thread(target=worker, daemon=True).start()

    def me(request: Request):
        u = sessions.get(request.cookies.get('who', ''))
        if not u:
            raise No('请先选一个身份进来', 401)
        return u

    @app.exception_handler(No)
    async def refused(request, e):
        return JSONResponse({'error': str(e)}, status_code=e.code)

    @app.middleware('http')
    async def headers(request, call_next):
        r = await call_next(request)
        r.headers['Cache-Control'] = 'no-store'
        r.headers['X-Content-Type-Options'] = 'nosniff'
        r.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'"
        return r

    @app.get('/')
    def page():
        return FileResponse(HERE / 'static' / 'index.html', media_type='text/html; charset=utf-8')

    @app.get('/app.js')
    def script():
        return FileResponse(HERE / 'static' / 'app.js', media_type='text/javascript; charset=utf-8')

    @app.get('/app.css')
    def style():
        return FileResponse(HERE / 'static' / 'app.css', media_type='text/css; charset=utf-8')

    @app.post('/api/login')
    def login(response: Response, body: dict = Body(...)):
        u = USERS.get(body.get('who'))
        if not u:
            raise No('没有这个身份', 401)
        token = secrets.token_urlsafe(24)
        sessions[token] = u
        response.set_cookie('who', token, httponly=True, samesite='strict')
        store.log(u['name'], u['role'], '进入')
        return u | {'can': [a for a in roles.ACTIONS if roles.allowed(u['role'], a)]}

    @app.get('/api/words')
    def words():
        """界面要用的词：理由的中文说法、项目列表、单位列表。"""
        return {'why': WHY, 'items': [{'code': i['code'], 'zh': i['zh'], 'units': list(i['units'])} for i in names.ITEMS],
                'units': list(parse.UCUM), 'show': parse.SHOW, 'server': bool(flow.server), 'model': flow.use_model}

    @app.post('/api/reports')
    async def upload(request: Request, file: UploadFile = File(...)):
        u = me(request)
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise No('图片太大，请换一张 15 MB 以内的', 413)
        try:
            imaging.load(data)
        except Exception as e:  # noqa: BLE001 打不开就是打不开，不细分
            raise No('这不是能打开的图片（支持 JPG、PNG、WebP）', 415) from e
        rid, fresh = flow.upload(u, data)
        if fresh:
            todo.put(rid)
            if wait:
                todo.join()
        return {'id': rid, 'fresh': fresh}

    @app.get('/api/reports')
    def listing(request: Request):
        need(me(request), 'view')
        return [{'id': r['id'], 'status': r['status'], 'created_at': r['created_at'], 'created_by': r['created_by'], 'entered_by': r['entered_by'],
                 'patient': privacy.mask('name', r['name'] or ''), 'kind': r['data'].get('kind'), 'hospital': r['data'].get('hospital')} for r in store.listing()]

    @app.get('/api/reports/{rid}')
    def one(rid: str, request: Request):
        need(me(request), 'view')
        r = store.get(rid)
        if not r:
            raise No('没有这张单子', 404)
        return view(r, store.who(rid))

    @app.get('/api/reports/{rid}/image')
    def image(rid: str, request: Request, once_key: str = ''):
        """默认给遮住个人信息的图；写了原因的人拿一次性的钥匙看原图。"""
        need(me(request), 'view')
        r = store.get(rid)
        if not r:
            raise No('没有这张单子', 404)
        img = imaging.load(r['image'])
        if not (once_key and once.pop(once_key, None) == rid):
            h, w = img.shape[:2]
            polys = [p['poly'] for p in r['data'].get('pii', []) if p['poly']]
            if r['status'] in ('识别中', '读不了'):   # 还不知道姓名在哪，整张先不给看
                raise No('还不知道姓名、号码在图上哪里，默认不显示这张图', 409)
            img = privacy.cover(img, [[[x * w, y * h] for x, y in q] for q in polys])
        from .pipeline import jpeg
        return Response(jpeg(img), media_type='image/jpeg')

    @app.post('/api/reports/{rid}/touch')
    def touch(rid: str, request: Request, body: dict = Body(...)):
        flow.touch(me(request), rid, body)
        r = store.get(rid)
        return view(r, store.who(rid))

    @app.post('/api/reports/{rid}/hand_over')
    def hand_over(rid: str, request: Request, body: dict = Body(...)):
        flow.hand_over(me(request), rid, bool(body.get('same_person')))
        return {'ok': True}

    @app.post('/api/reports/{rid}/send_back')
    def send_back(rid: str, request: Request, body: dict = Body(...)):
        flow.send_back(me(request), rid, body.get('note', ''))
        return {'ok': True}

    @app.post('/api/reports/{rid}/submit')
    def submit(rid: str, request: Request):
        return flow.submit(me(request), rid)

    @app.get('/api/reports/{rid}/fhir')
    def export(rid: str, request: Request):
        u = me(request)
        need(u, 'export')
        r = store.get(rid)
        if not r or not r['fhir']:
            raise No('还没有可以导出的文件：先由复核的人提交', 404)
        store.log(u['name'], u['role'], '导出 FHIR 文件', rid)
        return Response(r['fhir'], media_type='application/fhir+json; charset=utf-8', headers={'Content-Disposition': f'attachment; filename="{rid}.fhir.json"'})

    @app.get('/api/reports/{rid}/summary')
    def summary(rid: str, request: Request):
        return flow.summary(me(request), rid)

    @app.post('/api/reports/{rid}/summary')
    def confirm(rid: str, request: Request):
        return flow.summary(me(request), rid, confirm=True)

    @app.post('/api/reports/{rid}/reveal')
    def reveal(rid: str, request: Request, body: dict = Body(...)):
        what = body.get('what')
        text = flow.reveal(me(request), rid, what, body.get('reason', ''))
        if what == 'image':
            key = secrets.token_urlsafe(16)
            once[key] = rid
            return {'image': f'/api/reports/{rid}/image?once_key={key}'}
        return {'text': text}

    @app.get('/api/audit')
    def audit(request: Request, seq: int = 0, mark: str = ''):
        need(me(request), 'audit')
        good, text = store.verify((seq, mark) if seq and mark else None)
        n, last = store.last_mark()
        return {'good': good, 'text': text, 'last': {'seq': n, 'mark': last}, 'rows': [{k: r[k] for k in ('seq', 'at', 'actor', 'role', 'action', 'target', 'detail')} for r in store.audit()]}

    @app.get('/api/people')
    def people(request: Request):
        need(me(request), 'delete')
        return [{'key': p['key'], 'name': privacy.mask('name', p['name'] or ''), 'id': privacy.mask('id', p['id_no'] or ''), 'sheets': p['n']} for p in store.people()]

    @app.post('/api/people/{key}/forget')
    def forget(key: str, request: Request, body: dict = Body(...)):
        return {'deleted': flow.forget(me(request), key, body.get('reason', ''))}

    @app.get('/api/numbers')
    def numbers(request: Request):
        return flow.numbers(me(request))

    return app
