"""把一批单子从证据算到成绩。不碰图片、不调大模型：识别结果和大模型的回答都读存好的。

    python -m evaluate.run dev     调试卷
    python -m evaluate.run exam2   第二次考试（正式成绩）
    python -m evaluate.run shake   加考：45 张全是手抖拍糊的
    python -m evaluate.run exam1   第一次考试的卷子，用现在的程序再算一遍（卷子已经看过，只能叫"改后"；
                                   第一次考试当时的成绩在 results/first_exam/，不动）
"""
import contextlib
import datetime
import hashlib
import json
import pathlib
import sys

import numpy as np

from evaluate import score
from evaluate.read_images import out_path
from intake import model, names, pipeline, privacy, report

ROOT = pathlib.Path(__file__).resolve().parents[1]
TODAY = datetime.date(2026, 12, 24)
CONDITIONS = ['清楚', '歪斜', '模糊', '阴影', '盖章遮挡', '手写改数']
# 决定识别结果的全部源文件。考试时记下指纹，之后改了哪个，测试就会发现成绩和程序对不上
FROZEN = ['parse', 'names', 'imaging', 'ocr', 'evidence', 'extract', 'checks', 'report', 'privacy', 'model', 'pipeline']


def fingerprint():
    h = hashlib.sha256()
    for name in FROZEN:
        h.update((ROOT / 'intake' / f'{name}.py').read_bytes().replace(b'\r\n', b'\n'))
    h.update((ROOT / 'intake/items.json').read_bytes().replace(b'\r\n', b'\n'))
    return h.hexdigest()


def load_evidence(split, name, sha=None):
    p = out_path(split, name)
    if not p.exists():
        return None
    ev = json.loads(p.read_text(encoding='utf-8'))
    return ev if sha is None or ev['sha256'] == sha else None


def question_key(prompt):
    return hashlib.sha256((model.MODEL + prompt).encode()).hexdigest()[:20]


class Answers:
    """大模型的回答，存在 results/model/{split}.json 里，断了能续。

    also：另外几份存好的回答，只读不写（第一版认得的字少，问得多，那些回答单独存一份）。"""

    def __init__(self, split, live=False, also=()):
        folder = ROOT / 'results/model'
        kept = lambda name: json.loads((folder / f'{name}.json').read_text(encoding='utf-8')) if (folder / f'{name}.json').exists() else {}
        self.path, self.known = folder / f'{split}.json', kept(split)
        self.also = {k: v for name in also for k, v in kept(name).items()}
        self.live, self.missing, self.sent, self.seconds = live, 0, [], []

    def __call__(self, row, pii, codes):
        import time
        q = model.prompt(row, pii, codes)
        self.sent.append(model.row_text(row, pii))
        k = question_key(q)
        if k in self.also and k not in self.known:
            self.seconds.append(self.also[k]['seconds'])
            return self.also[k]['answer']
        if k not in self.known:
            if not self.live:
                self.missing += 1
                return None
            t = time.perf_counter()
            answer = model.ask(row, pii, codes)
            if answer is None:
                self.missing += 1
                return None
            self.known[k] = {'row': model.row_text(row, pii), 'answer': answer, 'seconds': round(time.perf_counter() - t, 2)}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text('{\n' + ',\n'.join(f'{json.dumps(a)}: {json.dumps(b, ensure_ascii=False)}' for a, b in self.known.items()) + '\n}\n', encoding='utf-8', newline='\n')
        self.seconds.append(self.known[k]['seconds'])
        return self.known[k]['answer']


def strip(ev, *keys):
    return {**ev, 'tokens': [{k: v for k, v in t.items() if k not in keys} for t in ev['tokens']]}


VARIANTS = {   # 拿掉一块，看少了它会怎样
    '完整做法': {},
    '不读第二遍': {'drop': ['again']},
    '不做算术核对': {'use_arithmetic': False},
    '不看笔迹和印章': {'drop': ['color', 'strike', 'uneven', 'thick']},
    '不放大小指数': {'drop': ['power']},
    '不用大模型': {'model': False},
    # 分列照旧，只凭识别分低和没读到来提醒，别的检查全拿掉
    '检查全拿掉': {'drop': ['again', 'color', 'strike', 'uneven', 'thick', 'gaps', 'power'], 'use_arithmetic': False,
              'keep': ['low_score', 'missing', 'name_unknown', 'name_close', 'name_conflict', 'unit_unknown', 'date_missing', 'model']},
    # 0 处里有多少是靠"整张不收"换来的
    '一张都不拒读': {'without': ['refusal']},
    # 画单子和查错用的是同一张常见范围表：拿掉它，看成绩是不是靠它
    '不用常见范围表': {'without': ['usual_ranges']},
    # 改后比第一版少的错，是检查拦下的，还是多拒读换来的
    '拒读线放回第一版的': {'without': ['new_refusal']},
}


@contextlib.contextmanager
def leaving_out(parts):
    """临时关掉识别程序里的一块，用完复原。识别程序本身一个字不改。"""
    limits, usual = (report.UNREADABLE, report.TOO_MANY_LOOKS), {c: i['usual'] for c, i in names.BY_CODE.items()}
    try:
        if 'refusal' in parts:
            report.UNREADABLE = report.TOO_MANY_LOOKS = 9
        if 'new_refusal' in parts:   # 第一版只看"认得勉强的字"占多少，没有"要人看的超过四成就拒读"这一条
            report.TOO_MANY_LOOKS = 9
        if 'usual_ranges' in parts:
            for i in names.BY_CODE.values():
                i['usual'] = [None, None]
        yield
    finally:
        report.UNREADABLE, report.TOO_MANY_LOOKS = limits
        for c, i in names.BY_CODE.items():
            i['usual'] = usual[c]


def outcomes_for(split, truth, ask, drop=(), use_model=True, keep=None, without=(), **switches):
    out, reports = [], {}
    for name, t in truth.items():
        ev = load_evidence(split, name, t['sha256'])
        with leaving_out(without):
            rep = pipeline.from_evidence(strip(ev, *drop), TODAY, ask if use_model else None, **switches)
        reports[name] = rep
        if keep is not None:
            for f in [f for r in rep['rows'] for f in r['fields'].values()] + list(rep['dates'].values()):
                f['why'] = [w for w in f['why'] if w in keep]
        out += score.score_sheet(name, t, rep, ev['H'])
    return out, reports


def privacy_check(split, truth, reports, sent):
    """打码漏掉几处：送给大模型的文字、默认显示的文字、默认显示的图片。"""
    import cv2

    from intake import workflow
    secrets = {name: [(p['type'], p['text']) for p in t['pii']] for name, t in truth.items()}
    everyone = {s for v in secrets.values() for _, s in v}
    sent_leaks = [s for text in sent for s in everyone if s in text.replace(' ', '')]
    # 更严的一问：就算把每一行都送出去，会不会漏
    all_rows = [model.row_text(r, rep['pii']) for rep in reports.values() for r in rep['rows']]
    row_leaks = [s for text in all_rows for s in everyone if s in text.replace(' ', '')]
    shown_leaks, picture_leaks, areas, spots = [], [], 0, 0
    for name, t in truth.items():
        rep, ev = reports[name], load_evidence(split, name)
        w, h = t['size']
        pipeline.place(rep, ev['H'], w, h)
        data = {'rows': rep['rows'], 'dates': rep['dates'], 'gaps': [{'poly': g['poly'], 'seen': None} for g in rep['gaps']], 'hospital': rep['hospital'], 'kind': rep['kind']}
        who = {k: f['value'] for k, f in rep['patient'].items()}
        page = json.dumps(workflow.view({'id': name, 'status': '', 'created_by': '', 'entered_by': '', 'reviewed_by': '', 'note': '', 'data': data}, who), ensure_ascii=False)
        shown_leaks += [(name, kind) for kind, s in secrets[name] if s in page]
        canvas = np.full((h, w, 3), 255, np.uint8)
        polys = [[[x * w, y * h] for x, y in p['poly']] for p in rep['pii']]
        covered = (privacy.cover(canvas, polys)[..., 0] < 200).astype(np.uint8)
        for p in t['pii']:
            m = np.zeros((h, w), np.uint8)
            cv2.fillPoly(m, [np.round(np.array(p['poly'])).astype(np.int32)], 1)
            share = float(covered[m > 0].mean()) if (m > 0).any() else 1.0
            spots += 1
            areas += share
            if share < .95:
                picture_leaks.append([name, p['type'], round(share, 3)])
    return {'places_printed': spots, 'sent_to_model': len(sent), 'leaks_sent_to_model': len(sent_leaks), 'rows_if_all_were_sent': len(all_rows), 'leaks_if_all_rows_were_sent': len(row_leaks),
            'leaks_in_shown_text': len(shown_leaks), 'leaks_in_picture': len(picture_leaks), 'picture_leak_list': picture_leaks}


def split_scores(truth, outcomes):
    groups = {}
    for name, t in truth.items():
        unseen = t['layout'] not in 'ABCDE'
        groups.setdefault('没见过的版式' if unseen else '见过的版式', []).append(name)
    for c in CONDITIONS:
        groups[c] = [n for n, t in truth.items() if t['condition'] == c]
    groups = {k: v for k, v in groups.items() if v}
    return {k: score.summary([o for o in outcomes if o['image'] in set(v)], v) for k, v in groups.items()}


def same_sheets(split, truth, outcomes):
    from evaluate.model_only import answered
    names = answered(split, truth)
    return score.summary([o for o in outcomes if o['image'] in set(names)], names) if names else None


def main(split, live=False):
    truth = {n: t for n, t in score.truth(split).items() if load_evidence(split, n, t['sha256'])}
    answers = Answers(split, live)
    outcomes, reports = outcomes_for(split, truth, answers)
    names = list(truth)
    result = {'split': split, 'today': str(TODAY), 'fingerprint': fingerprint(), 'all': score.summary(outcomes, names), 'groups': split_scores(truth, outcomes)}
    if split in ('exam2', 'shake'):
        result['frozen_commit'] = json.loads((ROOT / 'data' / split / 'exam.json').read_text(encoding='utf-8'))['frozen_commit']
    if split == 'exam1':
        result['note'] = '卷子已经看过，程序照着它改过，这是"改后"的成绩，不是考试成绩'
    if split == 'exam2':   # 和"只用大模型"比时，只取它答过的那些张
        result['same_sheets'] = same_sheets(split, truth, outcomes)
    result['model'] = {'asked': len(answers.sent), 'answered': len(answers.seconds), 'seconds_median': float(np.median(answers.seconds)) if answers.seconds else None,
                       'fields_filled': sum('model' in o['why'] for o in outcomes), 'fields_filled_right': sum('model' in o['why'] and o['ok'] for o in outcomes)}
    who = [(score.patient_fields(truth[n], reports[n]), reports[n]['refused']) for n in names]
    quiet = lambda w, k: k in w and not w[k]['ok'] and not w[k]['look']
    # 整张拒读的单子，录入台连病人信息也不给，所以分开数：silent 全算，silent_when_given 只算没拒读的
    result['patient'] = {k: {'printed': sum(k in w for w, _ in who), 'right': sum(k in w and w[k]['ok'] for w, _ in who), 'silent': sum(quiet(w, k) for w, _ in who),
                             'silent_when_given': sum(quiet(w, k) for w, refused in who if not refused)} for k in ('name', 'sex', 'age', 'id', 'phone')}
    result['privacy'] = privacy_check(split, truth, reports, answers.sent)
    secs = np.array([load_evidence(split, n)['seconds'] for n in names])
    cpu = np.array([load_evidence(split, n)['cpu_seconds'] for n in names])
    result['time'] = {'wall_median': round(float(np.median(secs)), 1), 'wall_p95': round(float(np.percentile(secs, 95)), 1), 'cpu_median': round(float(np.median(cpu)), 1)}
    levels = [(o, r) for o in outcomes if o['field'] == 'result' and o['row'] is not None for r in [truth[o['image']]['rows'][o['row']]]]
    result['reasons'] = {}
    for o in outcomes:
        for w in o['why']:
            c = result['reasons'].setdefault(w, [0, 0])
            c[0 if not o['ok'] else 1] += 1
    result['reasons'] = {k: {'wrong': v[0], 'right': v[1]} for k, v in sorted(result['reasons'].items(), key=lambda kv: -sum(kv[1]))}
    result['results_compared'] = len(levels)
    result['handwritten'] = sum('handwritten' in r for t in truth.values() for r in t['rows'])   # 手写改过的数一共几个
    result['variants'] = {}
    for label, opt in VARIANTS.items():
        opt = dict(opt)
        drop, use_model = opt.pop('drop', ()), opt.pop('model', True)
        asked = Answers(split, also=['first_version'])   # 不拒读时，本来拒掉的单子上也有要问的行
        o, _ = outcomes_for(split, truth, asked, drop, use_model, **opt)
        s = score.summary(o, names)
        result['variants'][label] = {k: s[k] for k in ('silent_errors', 'silent_per_1000', 'read_right', 'need_look')}
    folder = ROOT / 'results'
    (folder / f'outcomes_{split}.jsonl').write_text(''.join(json.dumps(o, ensure_ascii=False) + '\n' for o in outcomes), encoding='utf-8', newline='\n')
    (folder / f'score_{split}.json').write_text(json.dumps(result, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    return result, answers


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    r, a = main(sys.argv[1], '--ask' in sys.argv)
    s = r['all']
    print(f"{s['sheets']} 张，{s['fields']} 个字段：悄悄读错 {s['silent_errors']} 处（{s['silent_sheets']} 张），读对 {s['read_right']['value']:.1%}，要人看 {s['need_look']['value']:.1%}；大模型问了 {len(a.sent)} 行，缺回答 {a.missing}")
    for k, v in r['groups'].items():
        print('  ', k, v['sheets'], '张 悄悄读错', v['silent_errors'], '读对', f"{v['read_right']['value']:.1%}", '要人看', f"{v['need_look']['value']:.1%}")
    print('拿掉一块：', {k: (v['silent_errors'], v['read_right']['value'], v['need_look']['value']) for k, v in r['variants'].items()})
    print('打码：', r['privacy'])
    print('病人信息：', r['patient'])
    print('为什么要人看：', r['reasons'])
    print('用时：', r['time'])
