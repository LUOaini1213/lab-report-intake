"""故意改坏关键代码，看测试抓不抓得到。每改坏一处，对应的测试必须变红；没变红，说明测试是摆设。

    python scripts/mutation_check.py            全部跑一遍，结果写进 results/mutation_check.json
    python scripts/mutation_check.py --only 3 7 只跑第 3、7 处

在临时文件夹里改，不动仓里的代码。
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
# (文件, 原文, 改坏成, 这样会出什么事, 用哪些测试去抓)。原文是列表时，一次改几处
BREAK = [
    ('intake/parse.py', "sure and Decimal(m[1]) < Decimal(m[2])", "sure", '上下限印反了也不提醒', 'parse checks'),
    ('intake/parse.py', "return (m[1], m[2], sure) if m else None", "return (m[1], m[2], True) if m else None", '把字母 O 当 0 读，却说有把握', 'parse'),
    ('intake/parse.py', "        return '10^?/L', False", "        return '10^9/L', True", '小指数没认出来，悄悄当成 10^9', 'parse checks'),
    ('intake/names.py', "        if len(near) == 1:", "        if near:", '嗜酸、嗜碱分不清时随便挑一个', 'names'),
    ('intake/names.py', "    if exact and leftover:", "    if False:", '白蛋白/肌酐比值当成白蛋白', 'names'),
    ('intake/names.py', "    if any(how == 'conflict' for _, how in found) or len(exact) > 1:", "    if False:", '中文名和缩写打架也不提醒', 'names'),
    ('intake/extract.py', "out = [{'block': b, 'y': (p + q) / 2, 'after': i} for i, (p, q) in enumerate(zip(ys, ys[1:])) if q - p > 1.6 * pitch]", "out = []", '中间漏了一行不提醒', 'extract score'),
    ('intake/extract.py', "[y for y in feet if y > end]", "feet", '页脚的字把表格最后一行截掉', 'extract'),
    ('intake/extract.py', "            if run > best:", "            if best == 0:", '分列时见缝就切，不挑最宽的那条', 'extract'),
    ('intake/extract.py', "if n and (not after or re.match(", "if n and (True or re.match(", '把长名字拆成一个认识的短名字', 'names extract'),
    ('intake/checks.py', "    if low is not None and v < Decimal(low):\n        return 'L'\n    if high is not None and v > Decimal(high):", "    if low is not None and v < Decimal(low):\n        return 'L'\n    if high is not None and v >= Decimal(high):", '刚好等于上限也算偏高', 'checks'),
    ('intake/checks.py', "        bad.update(doubtful or members)", "        pass", '账对不上也不提醒', 'checks'),
    ('intake/checks.py', "if w not in ('low_score', 'reads_differ')]", "if False]", '账目把"压着笔迹"的提醒也撤掉了', 'checks'),
    ('intake/checks.py', "        elif r['level'] != 'N' and not mark:", "        elif False:", '箭头被认成数字 1 也不提醒', 'checks'),
    ('intake/checks.py', "SLACK = .004", "SLACK = .5", '算术核对放得太宽，形同虚设', 'checks'),
    ('intake/checks.py', "        if len(same) > 1:", "        if len(same) > 9:", '同一项目出现两次不提醒', 'checks'),
    ('intake/report.py', "    if any((normal(t) if t else None) != mine for t in again):", "    if False:", '两遍读数不一样也不提醒', 'checks'),
    ('intake/report.py', "        f['why'] = ['unit_guess']", "        f['why'] = []", '猜出来的单位不标"要人看"', 'checks'),
    ('intake/report.py', "        f['why'].append('two_numbers')", "        pass", '一格里有两个数（多半是手写改过）不提醒', 'extract'),
    ('intake/privacy.py', "        if name and not spot:", "        if False:", '条码下面又印一遍的姓名没遮住', 'privacy'),
    ('intake/privacy.py', "    s = LONG_NUMBER.sub(", "    _ = LONG_NUMBER.sub(", '没写字头的手机号送出去了', 'privacy'),
    ('intake/privacy.py', "        cv2.fillPoly(out, [np.round(q).astype(np.int32)], (70, 70, 70))", "        pass", '图上的姓名没涂掉', 'privacy workflow'),
    ('intake/model.py', "        if (v[0].isdigit() and (before.isdigit() or before == '.')) or (v[-1].isdigit() and (after.isdigit() or after == '.')):\n            continue", "        pass", '大模型从 22.5 里抠出 2.5 也算找到', 'model'),
    ('intake/model.py', "    if code in names.BY_CODE and shares_words(code, f['item']['text']):", "    if code in names.BY_CODE:", '大模型张冠李戴也照收', 'model'),
    ('intake/model.py', "privacy.scrub(p, pii) for p in parts if p", "p for p in parts if p", '姓名混在行里送给了大模型', 'model'),
    ('intake/fhir.py', "    return re.sub(r'\"@@(-?[\\d.]+)@@\"', r'\\1', s)", "    return re.sub(r'\"@@(-?[\\d.]+)@@\"', lambda m: str(float(m[1])), s)", '5.10 写成 5.1，98 写成 98.0', 'fhir'),
    ('intake/fhir.py', "{'≤': '<=', '≥': '>='}.get(r['op'], r['op'])", "'<'", '大于号写成小于号', 'fhir'),
    ('intake/server.py', "                if have[code][k] != v:", "                if False:", '读回来不一样也说写好了', 'fhir'),
    ('intake/server.py', "        if r.status_code in (401, 403):", "        if r.status_code in (401,):", '没权限说成对方不收', 'fhir workflow'),
    ('intake/workflow.py', "        if left:\n            raise No(f'还有 {len(left)} 处没处理，处理完才能交')", "", '没看完就能交给复核', 'workflow'),
    ('intake/workflow.py', "        if row['entered_by'] == user['name']:", "        if False:", '自己录的自己复核', 'workflow'),
    ('intake/workflow.py', "                self._recheck(d)", "                pass", '人敲错的数不再检查', 'workflow'),
    ('intake/workflow.py', "        reason = privacy.scrub((reason or '').strip(), self._pii(rid))", "        reason = (reason or '').strip()", '病人姓名写进了操作记录', 'workflow'),
    ('intake/workflow.py', "    if not roles.allowed(user['role'], action):", "    if False:", '谁都能做所有事', 'workflow'),
    ('intake/store.py', [("        self.db.execute('PRAGMA secure_delete=ON')", "        self.db.execute('PRAGMA secure_delete=OFF')"), ("            self.db.execute('VACUUM')", "            pass")], '',
     '按人删除以后，磁盘文件里还找得到姓名', 'workflow'),
    ('intake/store.py', "            if r['prev'] != prev or not hmac.compare_digest(r['mark'], self._mark(r, prev)):", "            if r['prev'] != prev:", '改了记录内容查不出来', 'workflow'),
    ('intake/roles.py', "    'delete': ('按人删除', {ADMIN}),", "    'delete': ('按人删除', {ADMIN, ENTRY}),", '录入的人也能删资料', 'workflow docs'),
    ('intake/app.py', "        if not (once_key and once.pop(once_key, None) == rid):", "        if not (once_key and once.get(once_key) == rid):", '看原图的钥匙能反复用', 'workflow'),
    ('intake/app.py', "            img = privacy.cover(img, [[[x * w, y * h] for x, y in q] for q in polys])", "            pass", '默认就给看没遮的原图', 'workflow'),
    ('intake/summary.py', "    low = [r for r in rows if r['level'] == 'L']", "    low = []", '摘要漏掉偏低的项目', 'workflow'),
    ('intake/imaging.py', "    return even_light(img.max(axis=2))", "    return even_light(img.min(axis=2))", '印章变得更黑，盖住数字', 'images'),
    ('intake/imaging.py', "    k0, k1 = _search(columns, 0, 0, .08, .12)", "    k0, k1 = 0, 0", '拍歪的单子列对不齐', 'images'),
    ('intake/evidence.py', "        if .22 < mid < .78 and (y1 - y0) < .45 * h:", "        if (y1 - y0) < .45 * h:", '下划线当成划掉', 'images'),
    ('intake/report.py', "    if out['unclear'] > UNREADABLE:", "    if False:", '糊到认不出的照片也硬给一张表', 'extract score'),
    ('intake/report.py', "    if v[-1] == '1' and v[-2] != '.' and last > .33 and", "    if False and", '箭头糊成的 1 当成数字', 'checks'),
    ('intake/report.py', "    ignore = ({'again'} if not use_second_read else set()) | ({'strike', 'thick'} if evidence.get('sharpness', 1e9) < 100 else set())", "    ignore = set()", '照片一糊就到处误报划线', 'checks'),
    ('intake/checks.py', "    if '.' not in v and (point or", "    if False and (point or", '丢了小数点不提醒', 'checks'),
    ('intake/privacy.py', "    if unsure:", "    if False:", '没找准姓名时也只遮一小块', 'privacy'),
    ('intake/extract.py', "                gaps.append({'block': b, 'y': r['y'], 'after': -1})", "                pass", '拼不成一行的悄悄丢掉', 'extract'),
    ('intake/evidence.py', "    return round(max(w) / float(np.median(w)), 3)", "    return 1.0", '黑笔描改的数看不出来', 'images'),
    ('intake/evidence.py', "    return [round(float((runs[1][0] - runs[0][1]) / high), 3), round(float((runs[-1][0] - runs[-2][1]) / high), 3)]", "    return [0.0, 0.0]", '量不出箭头前面的空', 'images'),
    ('intake/workflow.py', "        if not who.get('name'):", "        if False:", '没读到姓名也能一路交出去', 'workflow'),
    ('intake/store.py', "        raw = f'{hospital}|{who}' if who else f'only|{rid}'", "        raw = f'{hospital}|{who}'", '两个没读出名字的病人并成一个人', 'workflow'),
    ('intake/fhir.py', "    return hashlib.sha256(raw.encode()).hexdigest()[:32]", "    return uuid.uuid4().hex", '同一张单子每次编号都不同，重复写入', 'fhir'),
    ('intake/checks.py', "            if printed and usual and Decimal(printed) > 0 and not 1 / 3 <=", "            if False and not 1 / 3 <=", '范围的上下限一起丢了小数点，不提醒', 'checks'),
    ('intake/report.py', "> TOO_MANY_LOOKS * len(every):", "> 9 * len(every):", '大半要人看的单子也不拒读', 'extract'),
    ('intake/privacy.py', "        for m in ANY_NUMBER.finditer(text):", "        for m in []:", '没见过的字头后面，号码露在外面', 'privacy'),
    ('intake/ocr.py', "            turn += 180", "            turn += 0", '倒着拍的照片转不回来', 'ocr'),
    ('intake/workflow.py', "    order = [r['id'] for r in report.in_reading_order(d)]", "    if d.get('error'):\n        return {'id': store_row['id'], 'status': store_row['status'], 'advice': d['advice'], 'rows': []}\n    order = [r['id'] for r in report.in_reading_order(d)]", '拒读的单子，网页停在"正在识别"不动', 'workflow'),
    ('intake/workflow.py', "'unreadable': sum(r['status'] == '读不了' for r in recent)", "'unreadable': 0", '每周数字里不报没读出来的张数', 'workflow'),
    ('evaluate/score.py', "        c[3] += (not o['ok'] and not o['look'])", "        c[3] += 0", '成绩单不报悄悄读错', 'score'),
    ('evaluate/score.py', "abs(ry - y) < .75 * h", "abs(ry - y) < 30 * h", '数值跑到别的行也算读对', 'score'),
    # 下面几处是复查的人另外挑的，原来的测试抓不到，补了测试
    ('intake/report.py', "                if any(a is None or a[0] != got[0] for a in again):", "                if False:", '日期两遍读得不一样也不提醒', 'checks'),
    ('intake/server.py', "        if len(reports) != 1:", "        if not reports:", '服务器上有两份同号报告也说写好了', 'fhir'),
    ('intake/summary.py', "    high = [r for r in rows if r['level'] == 'H']", "    high = []", '摘要漏掉偏高的项目', 'workflow'),
    ('evaluate/run.py', "            if share < .95:", "            if share < .05:", '图上漏遮了也少报', 'score'),
    ('evaluate/fixed_positions.py', "    elif min(t['score'] for t in tokens) < LOW:", "    elif False:", '对照一的提醒被拿掉，显得它更差', 'score'),
]


def run(where, tests):
    files = [str(pathlib.Path('tests') / f'test_{t}.py') for t in tests.split()]
    env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'OMP_NUM_THREADS': '2'}
    for _ in range(3):   # 卡住不算抓到：重来
        try:
            r = subprocess.run([sys.executable, '-m', 'pytest', '-x', '-q', '-p', 'no:cacheprovider', *files], cwd=where, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
            break
        except subprocess.TimeoutExpired:
            print('超时，重来一次', tests, flush=True)
    else:
        raise SystemExit('测试连着卡住三次：' + tests)
    failed = [line.split(' ')[1] for line in r.stdout.splitlines() if line.startswith('FAILED')]
    return r.returncode, failed[:1]


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', type=int, nargs='*')
    ap.add_argument('--check', action='store_true', help='有一处没抓到就算失败（给自动检查用）')
    a = ap.parse_args()
    out, t0 = [], time.time()
    with tempfile.TemporaryDirectory() as tmp:
        where = pathlib.Path(tmp) / 'repo'
        shutil.copytree(ROOT, where, ignore=shutil.ignore_patterns('.git', 'img', 'local_data', '_work', '__pycache__', '.pytest_cache', '*.mp4', '*.gif'))
        (where / 'data/dev/img').mkdir(parents=True)     # 图片太大不整个拷，只带上测试要重读的那一张
        shutil.copy(ROOT / 'data/dev/img/dev_009.jpg', where / 'data/dev/img')
        every = sorted({t for b in BREAK for t in b[4].split()})
        code, failed = run(where, ' '.join(every))
        if code:
            raise SystemExit(f'没改坏之前测试就不过：{failed}')
        for i, (file, old, new, harm, tests) in enumerate(BREAK, 1):
            if a.only and i not in a.only:
                continue
            path = where / file
            good = path.read_text(encoding='utf-8')
            bad = good
            for a_, b_ in ([(old, new)] if isinstance(old, str) else old):
                assert good.count(a_) == 1, f'第 {i} 处：{file} 里要改的那段出现了 {good.count(a_)} 次'
                bad = bad.replace(a_, b_)
            path.write_text(bad, encoding='utf-8', newline='\n')
            code, failed = run(where, tests)
            path.write_text(good, encoding='utf-8', newline='\n')
            out.append({'n': i, 'file': file, 'harm': harm, 'caught': code != 0, 'by': failed[0] if failed else None})
            print(i, '抓到' if code else '没抓到', file, harm, failed, flush=True)
    caught = sum(x['caught'] for x in out)
    print(f'改坏 {len(out)} 处，抓到 {caught} 处，用了 {time.time() - t0:.0f} 秒')
    if not a.only:
        (ROOT / 'results/mutation_check.json').write_text(json.dumps({'planted': len(out), 'caught': caught, 'list': out}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    if a.check and caught < len(out):
        sys.exit(1)
