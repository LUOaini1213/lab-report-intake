"""在调试卷上看成绩和错在哪。只用来改程序，不出正式数字。"""
import argparse
import collections
import datetime
import json
import sys

from evaluate import score
from evaluate.read_images import out_path
from intake import report as rp

TODAY = datetime.date(2026, 12, 24)

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('--show', default='silent')
    ap.add_argument('--only', nargs='*')
    ap.add_argument('--no-arith', action='store_true')
    ap.add_argument('--no-second', action='store_true')
    a = ap.parse_args()
    t = score.truth('dev')
    allo, names = [], []
    for n in t:
        p = out_path('dev', n)
        if not p.exists() or (a.only and n not in a.only):
            continue
        ev = json.loads(p.read_text(encoding='utf-8'))
        if ev['sha256'] != t[n]['sha256']:
            continue
        rep = rp.build(ev, TODAY, use_arithmetic=not a.no_arith, use_second_read=not a.no_second)
        o = score.score_sheet(n, t[n], rep, ev['H'])
        names.append(n)
        allo += o
        bad = [x for x in o if not x['ok'] and not x['look']]
        print(n, t[n]['layout'], t[n]['kind'], t[n]['condition'], '字段', len(o), '对', sum(x['ok'] for x in o), '看', sum(x['look'] for x in o), '悄悄错', len(bad), '' if rep['header_found'] else '没找到表头', '漏行提醒', len(rep['gaps']))
        for x in o:
            if a.show == 'silent' and not x['ok'] and not x['look'] or a.show == 'wrong' and not x['ok'] or a.show == 'look' and x['look']:
                print('    ', x['row'], x['field'], '应为', x['want'], '读成', x['got'], x['why'], '多读' if x.get('extra') else '')
    print(json.dumps(score.summary(allo, names), ensure_ascii=False, indent=1))
    print(collections.Counter((w, x['ok']) for x in allo if x['look'] for w in x['why']).most_common(60))
