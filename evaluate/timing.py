"""一张单子从图片到表格要多久。考试卷每种拍照情况取两张，一张接一张跑。电脑忙不忙影响很大，所以墙上时间和处理器时间都记。

    python -m evaluate.timing
"""
import json
import pathlib
import platform
import sys
import time

import numpy as np

from evaluate import score
from evaluate.run import CONDITIONS, TODAY
from intake import ocr, pipeline

ROOT = pathlib.Path(__file__).resolve().parents[1]

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    truth = score.truth('exam2')
    picks = [n for c in CONDITIONS for n in [k for k, t in truth.items() if t['condition'] == c][:2]]
    first = (ROOT / 'data/exam2/img' / f'{picks[0]}.jpg').read_bytes()
    t = time.perf_counter()
    pipeline.read_sheet(first, TODAY, use_model=False)
    warm = time.perf_counter() - t
    wall, cpu = [], []
    for n in picks:
        data = (ROOT / 'data/exam2/img' / f'{n}.jpg').read_bytes()
        t, c = time.perf_counter(), time.process_time()
        pipeline.read_sheet(data, TODAY, use_model=False)
        wall.append(time.perf_counter() - t)
        cpu.append(time.process_time() - c)
        print(n, round(wall[-1], 1), '秒，处理器', round(cpu[-1], 1), '秒', flush=True)
    out = {'machine': platform.processor(), 'threads': ocr.THREADS, 'sheets': len(picks), 'first_sheet_with_loading': round(warm, 1), 'wall_median': round(float(np.median(wall)), 1),
           'wall_max': round(max(wall), 1), 'cpu_median': round(float(np.median(cpu)), 1)}
    (ROOT / 'results/timing.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(out)
