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


@pytest.mark.parametrize('lines,summary', [('outcomes_test.jsonl', 'score_test.json'), ('outcomes_dev.jsonl', 'score_dev.json'), ('outcomes_test_fixed.jsonl', 'baseline_fixed_test.json'), ('outcomes_test_model.jsonl', 'baseline_model_test.json')])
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


def test_recogniser_has_not_changed_since_the_exam():
    exam, result = json.loads((ROOT / 'data/test/exam.json').read_text(encoding='utf-8')), load('score_test.json')
    assert exam['fingerprint_when_drawn'] == result['fingerprint'] == fingerprint(), '识别程序改过了：成绩要标"改后"，不能替换原成绩'
    old = subprocess.run(['git', 'show', f"{exam['frozen_commit']}:intake/{FROZEN[0]}.py"], cwd=ROOT, capture_output=True)
    if old.returncode:
        pytest.skip('这份拷贝里没有完整的提交历史')
    h = hashlib.sha256()
    for f in [f'intake/{n}.py' for n in FROZEN] + ['intake/items.json']:
        h.update(subprocess.run(['git', 'show', f"{exam['frozen_commit']}:{f}"], cwd=ROOT, capture_output=True, check=True).stdout.replace(b'\r\n', b'\n'))
    assert h.hexdigest() == fingerprint()


@pytest.mark.parametrize('split', ['dev', 'test'])
def test_pictures_answers_and_readings_belong_together(split):
    truth = score.truth(split)
    assert len(truth) == 60
    for name, t in truth.items():
        sha = hashlib.sha256((ROOT / 'data' / split / 'img' / t['image']).read_bytes()).hexdigest()
        ev = json.loads((RES / 'ocr' / split / f'{name}.json').read_text(encoding='utf-8'))
        assert sha == t['sha256'] == ev['sha256'], name


def test_exam_is_what_the_scoring_page_promised():
    truth = score.truth('test').values()
    assert sum(t['layout'] in 'ABCDE' for t in truth) == 36 and sum(t['layout'] in 'FG' for t in truth) == 24
    assert all(sum(t['condition'] == c for t in truth) == 10 for c in CONDITIONS)
    dev = {t['patient']['name'] for t in score.truth('dev').values()}
    assert not dev & {t['patient']['name'] for t in truth}


def test_questions_sent_to_the_model_hold_no_personal_data():
    for split in ('dev', 'test'):
        secrets = {p['text'] for t in score.truth(split).values() for p in t['pii']}
        text = (RES / 'model' / f'{split}.json').read_text(encoding='utf-8')
        assert not [s for s in secrets if s in text]


def test_readme_numbers_come_from_the_results():
    import fill_docs
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    table = fill_docs.numbers()
    marks = fill_docs.MARK.findall(text)
    assert len(marks) > 60
    for name, shown in marks:
        assert shown == table[name][0], f'{name}：README 写 {shown}，结果是 {table[name][0]}'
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
    split = json.loads((ROOT / 'scripts/demo_picks.json').read_text(encoding='utf-8'))['split']
    for s in demo['sheets']:
        for p in score.truth(split)[s['id']]['pii']:
            assert p['text'] not in page
