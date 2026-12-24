"""一条命令重算全部成绩：python run_all.py

默认从存好的识别结果和大模型回答算起，几分钟，不用联网、不用大模型。
    --read    连图片识别也重来一遍（120 张，看电脑快慢，十几分钟到一个多小时）
    --ask     连大模型也重问一遍（要开着 Ollama 和 qwen3.5:4b，一个小时左右）
    --check   算完和仓里存的比，有不一样就报错（自动检查用；不重做演示网页）
真服务器那一项（results/hapi.json）要先起 HAPI，单独跑 scripts/hapi_roundtrip.py。
"""
import argparse
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent


def step(title, *cmd):
    print('==', title, flush=True)
    subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)


def fhir_without_server():
    """60 张考试卷的标准答案都转成 FHIR，用 fhir.resources 检查结构。"""
    sys.path.insert(0, str(ROOT / 'scripts'))
    from hapi_roundtrip import confirmed

    from intake import fhir
    truth = json.loads((ROOT / 'data/test/truth.json').read_text(encoding='utf-8'))
    bundles = [fhir.bundle(confirmed(t)) for t in truth]
    out = {'sheets': len(bundles), 'resources': sum(len(b['entry']) for b in bundles), 'problems': sum(len(fhir.problems(b)) for b in bundles)}
    (ROOT / 'results/fhir_check.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(out)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ('--read', '--ask', '--check'):
        ap.add_argument(flag, action='store_true')
    a = ap.parse_args()
    if a.read:
        for split in ('dev', 'test'):
            step(f'识别图片：{split}', '-m', 'evaluate.read_images', split, '--force')
    if a.ask:
        for split in ('dev', 'test'):
            (ROOT / f'results/model/{split}.json').unlink(missing_ok=True)
        (ROOT / 'results/model_only/test.json').unlink(missing_ok=True)
        step('只用大模型那组对照', '-m', 'evaluate.model_only', 'ask', 'test', '--minutes', '999')
    for split in ('dev', 'test'):
        step(f'打分：{split}', '-m', 'evaluate.run', split, *(['--ask'] if a.ask else []))
    step('对照一：OCR 加固定位置', '-m', 'evaluate.fixed_positions', 'test')
    step('对照二：只用大模型', '-m', 'evaluate.model_only', 'score', 'test')
    print('== FHIR 结构检查')
    fhir_without_server()
    step('把数字写进说明', 'scripts/fill_docs.py')
    if not a.check:
        step('做演示网页', 'scripts/build_demo.py')
        sys.exit()
    changed = subprocess.run(['git', 'status', '--porcelain', 'results', 'README.md', 'docs'], cwd=ROOT, capture_output=True, text=True).stdout
    if changed.strip():
        subprocess.run(['git', '--no-pager', 'diff', '--stat', 'results', 'README.md', 'docs'], cwd=ROOT)
        raise SystemExit('重算的结果和仓里存的不一样：\n' + changed)
    print('重算的结果和仓里存的完全一致')
