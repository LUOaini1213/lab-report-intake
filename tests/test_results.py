"""成绩单经得起重算：数字能从逐字段的记录里算回来，考试以后识别程序没有动过，图和答案对得上。"""
import hashlib
import json
import pathlib
import re
import subprocess
import sys

import pytest

from evaluate import score
from evaluate.run import CONDITIONS, FROZEN, fingerprint

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
RES = ROOT / 'results'


def load(name):
    return json.loads((RES / name).read_text(encoding='utf-8'))


@pytest.mark.parametrize('lines,summary', [('outcomes_exam2.jsonl', 'score_exam2.json'), ('outcomes_shake.jsonl', 'score_shake.json'), ('outcomes_exam1.jsonl', 'score_exam1.json'), ('outcomes_dev.jsonl', 'score_dev.json'), ('outcomes_exam2_fixed.jsonl', 'baseline_fixed_exam2.json'),
                                           ('outcomes_exam2_model.jsonl', 'baseline_model_exam2.json'), ('first_exam/outcomes.jsonl', 'first_exam/score.json'), ('first_exam/outcomes_fixed.jsonl', 'first_exam/baseline_fixed.json')])
def test_totals_can_be_counted_again_from_single_fields(lines, summary):
    """不用打分程序的汇总函数，另写几行从头数一遍。"""
    out = [json.loads(line) for line in (RES / lines).read_text(encoding='utf-8').splitlines()]
    want = load(summary)['all']
    real = [o for o in out if not o.get('extra')]
    assert want['fields'] == len(real)
    assert want['silent_errors'] == len([o for o in out if o['ok'] is False and o['look'] is False])
    assert want['read_right']['value'] == round(len([o for o in real if o['ok']]) / len(real), 4)
    assert want['need_look']['value'] == round(len([o for o in real if o['look']]) / len(real), 4)
    assert want['sheets'] == len({o['image'] for o in out})


def test_first_exam_is_kept_as_it_was():
    """没及格的那次照原样留着：指纹是第一版程序的，不是现在的。"""
    exam, kept, after = json.loads((ROOT / 'data/exam1/exam.json').read_text(encoding='utf-8')), load('first_exam/score.json'), load('score_exam1.json')
    assert exam['fingerprint_when_drawn'] == kept['fingerprint'] != fingerprint() == after['fingerprint']
    assert kept['all']['silent_per_1000']['value'] > 2, '第一次没到及格线，说明里要照实写'
    assert '改后' in after['note']


def test_leaving_a_part_out_does_not_stick():
    """拿掉一块只是临时的：算完要复原，不然后面的成绩都跟着变。"""
    from evaluate.run import leaving_out
    from intake import names, report
    before = report.UNREADABLE, report.TOO_MANY_LOOKS, names.BY_CODE['K']['usual']
    with leaving_out(['refusal', 'usual_ranges']):
        assert report.TOO_MANY_LOOKS > 1 and report.UNREADABLE > 1 and not any(names.BY_CODE['K']['usual'])
    assert before == (report.UNREADABLE, report.TOO_MANY_LOOKS, names.BY_CODE['K']['usual']) and all(before[2])


def test_the_first_version_was_not_handicapped():
    """和第一版比，它要问大模型的每一行都得有回答；不然它吃亏，比出来的差距是假的。"""
    old = load('first_version.json')
    assert [old[p]['model_answers_missing'] for p in ('exam2', 'shake')] == [0, 0]


def test_old_version_sat_the_same_papers():
    old, first = load('first_version.json'), load('first_exam/score.json')
    for paper in ('exam2', 'shake'):
        assert old[paper]['fingerprint'] == first['fingerprint'], '不是第一次考试那一版'
        assert old[paper]['all']['fields'] == load(f'score_{paper}.json')['all']['fields']


@pytest.mark.parametrize('paper', ['exam2', 'shake'])
def test_recogniser_has_not_changed_since_the_exam(paper):
    exam, result = json.loads((ROOT / 'data' / paper / 'exam.json').read_text(encoding='utf-8')), load(f'score_{paper}.json')
    assert exam['fingerprint_when_drawn'] == result['fingerprint'] == fingerprint(), '识别程序改过了：成绩要标"改后"，不能替换原成绩'
    old = subprocess.run(['git', 'show', f"{exam['frozen_commit']}:intake/{FROZEN[0]}.py"], cwd=ROOT, capture_output=True)
    if old.returncode:
        pytest.skip('这份拷贝里没有完整的提交历史')
    h = hashlib.sha256()
    for f in [f'intake/{n}.py' for n in FROZEN] + ['intake/items.json']:
        h.update(subprocess.run(['git', 'show', f"{exam['frozen_commit']}:{f}"], cwd=ROOT, capture_output=True, check=True).stdout.replace(b'\r\n', b'\n'))
    assert h.hexdigest() == fingerprint()


@pytest.mark.parametrize('split', ['dev', 'exam1', 'exam2', 'shake'])
def test_pictures_answers_and_readings_belong_together(split):
    truth = score.truth(split)
    assert len(truth) == (45 if split == 'shake' else 60)
    for name, t in truth.items():
        sha = hashlib.sha256((ROOT / 'data' / split / 'img' / t['image']).read_bytes()).hexdigest()
        ev = json.loads((RES / 'ocr' / split / f'{name}.json').read_text(encoding='utf-8'))
        assert sha == t['sha256'] == ev['sha256'], name


def test_overwritten_digits_were_tried_on_this_version():
    r = load('overwrite.json')
    assert r['fingerprint'] == fingerprint(), '识别程序改过了，要重跑 python -m evaluate.overwrite'
    assert r['changed']['numbers'] == sum(r['changed'][k] for k in ('noticed', 'quiet_but_right', 'quiet_and_wrong'))


def test_exam_is_what_the_scoring_page_promised():
    seen_names, seen_layouts = {t['patient']['name'] for t in score.truth('dev').values()}, set('ABCDE')
    for exam in ('exam1', 'exam2'):
        truth = score.truth(exam).values()
        new = [t for t in truth if t['layout'] not in 'ABCDE']
        assert len(truth) == 60 and len(new) == 24 and not {t['layout'] for t in new} & seen_layouts
        assert all(sum(t['condition'] == c for t in truth) == 10 for c in CONDITIONS)
        assert not {t['patient']['name'] for t in truth} & seen_names
        seen_names |= {t['patient']['name'] for t in truth}
        seen_layouts |= {t['layout'] for t in new}
    shake = score.truth('shake').values()
    assert all('motion_blur' in t['photo'] for t in shake) and all(sum(t['layout'] == k for t in shake) == 5 for k in seen_layouts) and len(seen_layouts) == 9
    assert not {t['patient']['name'] for t in shake} & seen_names


def test_questions_sent_to_the_model_hold_no_personal_data():
    everyone = {s: {p['text'] for t in score.truth(s).values() for p in t['pii']} for s in ('dev', 'exam1', 'exam2', 'shake')}
    for split, secrets in [*everyone.items(), ('first_version', everyone['exam2'] | everyone['shake'])]:
        text = (RES / 'model' / f'{split}.json').read_text(encoding='utf-8')
        assert not [s for s in secrets if s in text], split


def test_readme_numbers_come_from_the_results():
    import fill_docs
    table = fill_docs.numbers()
    for file, least in zip(fill_docs.FILLED, (60, 10)):
        text = (ROOT / file).read_text(encoding='utf-8')
        marks = fill_docs.MARK.findall(text)
        assert len(marks) > least
        for name, shown in marks:
            assert shown == table[name][0], f'{name}：{file} 写 {shown}，结果是 {table[name][0]}'
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    # 表格和正文里不许有没标来源的百分数
    bare = re.sub(r'<!--n:.*?<!--/n-->', '', text, flags=re.S)
    assert not re.findall(r'\d+(?:\.\d+)?%', bare)


def test_planted_faults_were_all_caught():
    r = load('mutation_check.json')
    assert r['planted'] >= 40 and r['caught'] == r['planted']


def test_demo_page_works_offline_and_hides_people():
    page = (ROOT / 'docs/demo.html').read_text(encoding='utf-8')
    assert not re.findall(r'<(?:script|img|link|iframe)[^>]+(?:src|href)="(?:https?:)?//', page)
    assert '<script src=' not in page and 'rel="stylesheet"' not in page
    assert '识别结果是录好的' in page and '不提供诊断' in page
    demo = json.loads(re.search(r'const DEMO = (.*?);</script>', page, re.S)[1].replace('<\\/', '</'))
    assert [s['id'] for s in demo['sheets']] == json.loads((ROOT / 'scripts/demo_picks.json').read_text(encoding='utf-8'))
    for s in demo['sheets']:
        for p in score.truth(s['id'].rsplit('_', 1)[0])[s['id']]['pii']:
            assert p['text'] not in page
