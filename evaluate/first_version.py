"""第一次考试没及格的那一版程序，拿出来再跑两件事：

1. 重做第一份卷子，确认存着的成绩（results/first_exam/）没有被改过；
2. 做后来的两份卷子（第二次考试、手抖的加考），和现在这版做同一份卷子比。
   分数变好，是程序变好了，还是卷子碰巧容易？这样一比就知道。结果写进 results/first_version.json。
   第一版认得的项目名少，要多问大模型一些行；那些回答单独存在 results/model/first_version.json，
   不补上的话，它有一百多行没有回答，比起来不公平。加 --ask 就现问缺的（要开着 Ollama）。

用的是 git 标签 first-exam 那一刻的整套代码。没有提交历史的拷贝（比如直接下载的压缩包）跑不了，会跳过。
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXTRA = ROOT / 'results/model/first_version.json'
TAG = 'first-exam'
# 在旧版的文件夹里跑：只算总分，不碰它的其他输出
SCORE = """
import json, sys
sys.path.insert(0, '.')
from evaluate import run, score
truth = score.truth('test')
answers = run.Answers('test', '--ask' in sys.argv)
outcomes, _ = run.outcomes_for('test', truth, answers)
print(json.dumps({'fingerprint': run.fingerprint(), 'all': score.summary(outcomes, list(truth)), 'model_answers_missing': answers.missing}))
"""


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def same_as_kept(there):
    """重做第一份卷子，比成绩本身：总分、分组、打码，以及每个字段对没对、提没提醒。
    （当时有一行问大模型超时了，另一行同样的问题又问到了，所以"由谁填的"会差一行，不影响成绩。）"""
    subprocess.run([sys.executable, '-m', 'evaluate.run', 'test'], cwd=there, check=True, stdout=subprocess.DEVNULL)
    then, kept = read(there / 'results/score_test.json'), read(ROOT / 'results/first_exam/score.json')
    lines = lambda f: [[o[k] for k in ('image', 'row', 'field', 'ok', 'look')] for o in map(json.loads, f.read_text(encoding='utf-8').splitlines())]
    return all(then[k] == kept[k] for k in ('all', 'groups', 'privacy', 'fingerprint')) and \
        lines(there / 'results/outcomes_test.jsonl') == lines(ROOT / 'results/first_exam/outcomes.jsonl')


def sit(there, paper, live=False):
    """把另一份卷子（图片除外）放到它认得的位置，算总分。文字识别那一步两版一样，直接用存好的识别结果。"""
    shutil.copy(ROOT / 'data' / paper / 'truth.json', there / 'data/test/truth.json')
    extra = read(EXTRA) if EXTRA.exists() else {}
    shared = {**read(ROOT / 'results/model' / f'{paper}.json'), **extra}
    (there / 'results/model/test.json').write_text(json.dumps(shared, ensure_ascii=False), encoding='utf-8')
    shutil.rmtree(there / 'results/ocr/test')
    shutil.copytree(ROOT / 'results/ocr' / paper, there / 'results/ocr/test')
    out = json.loads(subprocess.run([sys.executable, '-c', SCORE, *(['--ask'] if live else [])], cwd=there, check=True, capture_output=True, text=True, encoding='utf-8').stdout)
    if live:   # 新问到的留下来
        extra.update({k: v for k, v in read(there / 'results/model/test.json').items() if k not in shared})
        EXTRA.write_text('{\n' + ',\n'.join(f'{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}' for k, v in extra.items()) + '\n}\n', encoding='utf-8', newline='\n')
    return out


def main(live=False):
    if subprocess.run(['git', 'rev-parse', '-q', '--verify', TAG + '^{commit}'], cwd=ROOT, capture_output=True).returncode:
        print('这份拷贝里没有完整的提交历史，跳过')
        return
    out = {'note': '第一次考试没及格的那一版程序，做后来的两份卷子', 'version': TAG}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        there = pathlib.Path(tmp) / 'then'
        subprocess.run(['git', 'archive', '--format=zip', '-o', str(there) + '.zip', TAG], cwd=ROOT, check=True)
        shutil.unpack_archive(str(there) + '.zip', there)
        for name in ('imaging', 'ocr', 'evidence'):
            if (there / f'intake/{name}.py').read_bytes().replace(b'\r\n', b'\n') != (ROOT / f'intake/{name}.py').read_bytes().replace(b'\r\n', b'\n'):
                raise SystemExit(f'两版的 {name}.py 不一样，不能共用存好的识别结果')
        if not same_as_kept(there):
            raise SystemExit('第一次考试存着的成绩，和用当时的程序算出来的不一样')
        print('第一次考试的成绩用当时的程序重算，完全一致')
        for paper in ('exam2', 'shake'):
            out[paper] = s = sit(there, paper, live)
            s = s['all']
            print(f"第一版做 {paper}：悄悄读错 {s['silent_errors']} 处（{s['silent_sheets']} 张），读对 {s['read_right']['value']:.1%}，要人看 {s['need_look']['value']:.1%}，拒读 {s['refused_sheets']} 张；大模型的回答缺 {out[paper]['model_answers_missing']} 行")
    (ROOT / 'results/first_version.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main('--ask' in sys.argv)
