"""把一批图读成"证据"，一张存一个文件，断了能接着跑。

    python -m evaluate.read_images dev [--limit 10] [--only dev_001 dev_002]
"""
import argparse
import hashlib
import json
import pathlib

from intake import evidence, imaging

ROOT = pathlib.Path(__file__).resolve().parents[1]


def out_path(split, name):
    return ROOT / 'results' / 'ocr' / split / (name + '.json')


def dump(ev):
    """一段文字占一行，方便看差异。"""
    head = {k: v for k, v in ev.items() if k != 'tokens'}
    lines = ',\n'.join(json.dumps(t, ensure_ascii=False) for t in ev['tokens'])
    return json.dumps(head, ensure_ascii=False)[:-1] + ', "tokens": [\n' + lines + '\n]}\n'


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('split', choices=['dev', 'exam1', 'exam2', 'shake'])
    ap.add_argument('--limit', type=int, default=999)
    ap.add_argument('--only', nargs='*')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--part', default='0/1', help='分几份同时跑：0/2 和 1/2')
    a = ap.parse_args()
    done, (k, n) = 0, map(int, a.part.split('/'))
    for path in sorted((ROOT / 'data' / a.split / 'img').glob('*.jpg'))[k::n]:
        out = out_path(a.split, path.stem)
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        fresh = out.exists() and json.loads(out.read_text(encoding='utf-8'))['sha256'] == sha   # 图没变就不重读
        if (a.only and path.stem not in a.only) or (fresh and not a.force):
            continue
        ev = evidence.gather(imaging.load(data))
        ev = {'image': path.name, 'sha256': sha, **ev}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(dump(ev), encoding='utf-8', newline='\n')
        print(path.name, len(ev['tokens']), '段', ev['seconds'], '秒，处理器', ev['cpu_seconds'], '秒', flush=True)
        done += 1
        if done >= a.limit:
            break
