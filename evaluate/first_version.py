"""第一次考试没及格的那一版程序，拿出来再跑两件事：

1. 重做第一份卷子，确认存着的成绩（results/first_exam/）没有被改过；
2. 做第二份卷子。第二次考好了，是程序变好了，还是卷子碰巧容易？让两版程序做同一份卷子，一比就知道。
   结果写进 results/first_version_on_exam2.json。

用的是 git 标签 first-exam 那一刻的整套代码。没有提交历史的拷贝（比如直接下载的压缩包）跑不了，会跳过。
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TAG = 'first-exam'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def score_with_it(there):
    subprocess.run([sys.executable, '-m', 'evaluate.run', 'test'], cwd=there, check=True, stdout=subprocess.DEVNULL)
    return read(there / 'results/score_test.json')


def same_as_kept(there, then):
    """比成绩本身：总分、分组、打码，以及每个字段对没对、提没提醒。
    （当时有一行问大模型超时了，另一行同样的问题又问到了，所以"由谁填的"会差一行，不影响成绩。）"""
    kept = read(ROOT / 'results/first_exam/score.json')
    lines = lambda f: [[o[k] for k in ('image', 'row', 'field', 'ok', 'look')] for o in map(json.loads, f.read_text(encoding='utf-8').splitlines())]
    return all(then[k] == kept[k] for k in ('all', 'groups', 'privacy', 'fingerprint')) and \
        lines(there / 'results/outcomes_test.jsonl') == lines(ROOT / 'results/first_exam/outcomes.jsonl')


def swap_paper(there):
    """把第二份卷子（图片除外）放到它认得的位置。文字识别那一步两版一样，所以直接用存好的识别结果。"""
    for old, new in (('data/test/truth.json', 'data/exam2/truth.json'), ('data/test/exam.json', 'data/exam2/exam.json'), ('results/model/test.json', 'results/model/exam2.json')):
        shutil.copy(ROOT / new, there / old)
    shutil.rmtree(there / 'results/ocr/test')
    shutil.copytree(ROOT / 'results/ocr/exam2', there / 'results/ocr/test')


def main():
    if subprocess.run(['git', 'rev-parse', '-q', '--verify', TAG + '^{commit}'], cwd=ROOT, capture_output=True).returncode:
        print('这份拷贝里没有完整的提交历史，跳过')
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        there = pathlib.Path(tmp) / 'then'
        subprocess.run(['git', 'archive', '--format=zip', '-o', str(there) + '.zip', TAG], cwd=ROOT, check=True)
        shutil.unpack_archive(str(there) + '.zip', there)
        for name in ('imaging', 'ocr', 'evidence'):
            if (there / f'intake/{name}.py').read_bytes().replace(b'\r\n', b'\n') != (ROOT / f'intake/{name}.py').read_bytes().replace(b'\r\n', b'\n'):
                raise SystemExit(f'两版的 {name}.py 不一样，不能共用存好的识别结果')
        first = score_with_it(there)
        if not same_as_kept(there, first):
            raise SystemExit('第一次考试存着的成绩，和用当时的程序算出来的不一样')
        print('第一次考试的成绩用当时的程序重算，完全一致')
        swap_paper(there)
        s = score_with_it(there)
    out = {'note': '第一版程序（第一次考试没及格的那版）做第二份卷子', 'version': TAG, 'fingerprint': s['fingerprint'], 'all': s['all'], 'groups': s['groups'],
           'model_answers_missing': s['model']['asked'] - s['model']['answered'], 'leaks_in_picture': s['privacy']['leaks_in_picture']}
    (ROOT / 'results/first_version_on_exam2.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(f"第一版做第二份卷子：悄悄读错 {s['all']['silent_errors']} 处（{s['all']['silent_sheets']} 张），读对 {s['all']['read_right']['value']:.1%}，要人看 {s['all']['need_look']['value']:.1%}")


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
