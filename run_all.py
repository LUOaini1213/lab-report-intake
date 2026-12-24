"""一条命令重算全部成绩：python run_all.py

默认从存好的识别结果和大模型回答算起，几分钟，不用联网、不用大模型。
    --read    连图片识别也重来一遍（180 张，看电脑快慢，半小时到两三个小时）
    --ask     连大模型也重问一遍（要开着 Ollama 和 qwen3.5:4b，一个小时左右）
    --check   算完和仓里存的比，有不一样就报错（自动检查用；不重做演示网页）
真服务器那一项（results/hapi.json）要先起 HAPI，单独跑 scripts/hapi_roundtrip.py。
"""
import argparse
import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent
SPLITS = ('dev', 'exam1', 'exam2')   # 调试卷；第一次考试的卷子（用现在的程序算，只能叫"改后"）；第二次考试


def step(title, *cmd):
    print('==', title, flush=True)
    subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)


def fhir_without_server():
    """60 张考试卷的标准答案都转成 FHIR，用 fhir.resources 检查结构。"""
    sys.path.insert(0, str(ROOT / 'scripts'))
    from hapi_roundtrip import confirmed

    from intake import fhir
    truth = json.loads((ROOT / 'data/exam2/truth.json').read_text(encoding='utf-8'))
    bundles = [fhir.bundle(confirmed(t)) for t in truth]
    out = {'sheets': len(bundles), 'resources': sum(len(b['entry']) for b in bundles), 'problems': sum(len(fhir.problems(b)) for b in bundles)}
    (ROOT / 'results/fhir_check.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(out)


def first_exam_again():
    """第一次考试的成绩，用当时那一版程序重算一遍，确认存着的记录没有被改过。"""
    import shutil
    import tempfile
    if subprocess.run(['git', 'rev-parse', '-q', '--verify', 'first-exam^{commit}'], cwd=ROOT, capture_output=True).returncode:
        print('这份拷贝里没有完整的提交历史，跳过')
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        there = pathlib.Path(tmp) / 'then'
        subprocess.run(['git', 'archive', '--format=zip', '-o', str(there) + '.zip', 'first-exam'], cwd=ROOT, check=True)
        shutil.unpack_archive(str(there) + '.zip', there)
        subprocess.run([sys.executable, '-m', 'evaluate.run', 'test'], cwd=there, check=True, stdout=subprocess.DEVNULL)
        # 比成绩本身：总分、分组、打码，以及每个字段对没对、提没提醒。
        # （当时有一行问大模型超时了，另一行同样的问题又问到了，所以"由谁填的"会差一行，不影响成绩。）
        then, kept = (json.loads(f.read_text(encoding='utf-8')) for f in (there / 'results/score_test.json', ROOT / 'results/first_exam/score.json'))
        lines = lambda f: [[o[k] for k in ('image', 'row', 'field', 'ok', 'look')] for o in map(json.loads, f.read_text(encoding='utf-8').splitlines())]
        same = all(then[k] == kept[k] for k in ('all', 'groups', 'privacy', 'fingerprint')) and lines(there / 'results/outcomes_test.jsonl') == lines(ROOT / 'results/first_exam/outcomes.jsonl')
        if not same:
            raise SystemExit('第一次考试存着的成绩，和用当时的程序算出来的不一样')
    print('第一次考试的成绩用当时的程序重算，完全一致')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ('--read', '--ask', '--check'):
        ap.add_argument(flag, action='store_true')
    ap.add_argument('--time', action='store_true', help='把用了几分钟记进 results/timing.json')
    a = ap.parse_args()
    start = time.time()
    if a.read:
        for split in SPLITS:
            step(f'识别图片：{split}', '-m', 'evaluate.read_images', split, '--force')
    if a.ask:
        for split in SPLITS:
            (ROOT / f'results/model/{split}.json').unlink(missing_ok=True)
        (ROOT / 'results/model_only/exam2.json').unlink(missing_ok=True)
        step('只用大模型那组对照', '-m', 'evaluate.model_only', 'ask', 'exam2', '--minutes', '999')
    for split in SPLITS:
        step(f'打分：{split}', '-m', 'evaluate.run', split, *(['--ask'] if a.ask else []))
    step('对照一：OCR 加固定位置', '-m', 'evaluate.fixed_positions', 'exam2')
    step('对照二：只用大模型', '-m', 'evaluate.model_only', 'score', 'exam2')
    print('== 第一次考试（没及格的那次）')
    first_exam_again()
    print('== FHIR 结构检查')
    fhir_without_server()
    if a.time:
        (ROOT / 'results/timing.json').write_text(json.dumps({'rerun_minutes': round((time.time() - start) / 60, 1)}) + '\n', encoding='utf-8', newline='\n')
    step('把数字写进说明', 'scripts/fill_docs.py')
    if not a.check:
        step('做演示网页', 'scripts/build_demo.py')
        sys.exit()
    changed = subprocess.run(['git', 'status', '--porcelain', 'results', 'README.md', 'docs'], cwd=ROOT, capture_output=True, text=True).stdout
    if changed.strip():
        subprocess.run(['git', '--no-pager', 'diff', '--stat', 'results', 'README.md', 'docs'], cwd=ROOT)
        raise SystemExit('重算的结果和仓里存的不一样：\n' + changed)
    print('重算的结果和仓里存的完全一致')
