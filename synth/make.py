"""画一批合成单子，连同标准答案一起存盘。

    python -m synth.make dev      调试卷 60 张
    python -m synth.make exam2    考试卷 60 张（程序冻结以后才跑，只跑一次）
    python -m synth.make shake    加考：45 张全是手抖拍糊的（同一个冻结版本，也只跑一次）

随机种子固定。需要装了中文字体的 Windows；画好的图已经放在仓里，一般不用重画。
"""
import datetime
import hashlib
import json
import pathlib
import sys

import cv2
import numpy as np

from .photo import CONDITIONS, add_handwriting, add_stamp, move, shoot
from .render import printed_ref, render
from .values import BIO, CBC, make_rows

ROOT = pathlib.Path(__file__).resolve().parents[1]
ITEMS = {i['code']: i for i in json.loads((ROOT / 'intake/items.json').read_text(encoding='utf-8'))}
KIND = {'CBC': '血常规', 'BIO': '生化'}
# 人名一看就是编的；考试卷用另外一组
NAMES = {'dev': ['张样例', '李测试', '王演示', '赵虚构', '陈样张', '刘假名', '周示例', '吴模拟'],
         'exam1': ['孙虚拟', '郑试样', '何编造', '罗假想', '钱空名', '冯样本', '蒋测样', '欧阳假名'],
         'exam2': ['许示范', '沈模型', '韩试用', '杨样品', '朱杜撰', '秦练习', '尤样板', '司徒假名'],
         'shake': ['邓例子', '曹试卷', '彭样稿', '曾假设', '萧虚设', '田演练', '董模板', '诸葛试写']}
SEED = {'dev': 20261101, 'exam1': 20261224, 'exam2': 20261225, 'shake': 20261226}
HAND = {'dev': ['hand1', 'hand2'], 'exam1': ['hand1', 'hand2', 'hand3', 'hand4'], 'exam2': ['hand1', 'hand3', 'hand4', 'hand5']}
FROZEN_AS = {'exam1': 'frozen', 'exam2': 'frozen2', 'shake': 'frozen2'}   # 每次考试前，识别程序冻结在哪个 git 标签


def patient(rng, split, spec):
    sex = rng.choice(['M', 'F'])
    age = int(rng.integers(20, 80))
    birth = 2026 - age
    card = f'000000{birth}{int(rng.integers(1, 13)):02d}{int(rng.integers(1, 29)):02d}{int(rng.integers(0, 1000)):04d}'
    number = f'0000{int(rng.integers(0, 10 ** 6)):06d}'
    return {'name': str(rng.choice(NAMES[split])), 'sex': '男' if sex == 'M' else '女', 'age': f'{age}岁',
            'id': card if spec.get('id_kind') == 'card' else number,
            'phone': f'100{int(rng.integers(0, 10 ** 8)):08d}',  # 100 开头不是真的手机号段
            'dept': str(rng.choice(['内科', '外科', '急诊科', '全科', '体检中心'])), 'specimen': '', 'doctor': '医生甲',
            'bed': f'{int(rng.integers(1, 60))}床'}, str(sex)


def pick_items(rng, kind, spec):
    codes = list(CBC if kind == 'CBC' else BIO)
    optional = ['P-LCR', 'RDW-SD', 'PCT', 'PDW'] if kind == 'CBC' else ['CK', 'LDH', 'CO2', 'MG', 'P', 'LDL-C', 'HDL-C', 'IBIL', 'GGT', 'ALP']
    drop = rng.choice(optional, size=int(rng.integers(0, len(optional) // 2 + 1)), replace=False)
    codes = [c for c in codes if c not in drop]
    if kind == 'CBC' and rng.random() < .5:
        codes.append(str(rng.choice(['CRP', 'HSCRP'])))
    if spec.get('max_rows') and len(codes) > spec['max_rows']:
        keep = sorted(rng.choice(len(codes), size=spec['max_rows'], replace=False))
        codes = [codes[k] for k in keep]
    return codes


def one(spec, kind, condition, split, rng):
    who, sex = patient(rng, split, spec)
    who['specimen'] = '全血' if kind == 'CBC' else '血清'
    codes = pick_items(rng, kind, spec)
    rows = make_rows(rng, kind, sex, codes, hct_ratio=spec.get('hct_ratio', False))
    sampled = datetime.datetime(2026, 10, 1, 7) + datetime.timedelta(days=int(rng.integers(0, 78)), minutes=int(rng.integers(0, 200)))
    reported = sampled + datetime.timedelta(minutes=int(rng.integers(45, 420)))
    sheet = {'patient': who, 'rows': rows, 'kind_text': KIND[kind], 'sampled': sampled, 'reported': reported,
             'zh': {c: ITEMS[c]['zh'] for c in codes}, 'abbr': {c: ITEMS[c]['abbrs'][0] for c in codes}}
    im, marks = render(spec, sheet, rng)
    hit, changed = [], {}
    if condition == '盖章遮挡':
        im, hit = add_stamp(im, marks, rng)
    if condition == '手写改数':
        im, changed = add_handwriting(im, marks, rows, rng, HAND[split])
    img, H, note = shoot(im, condition, rng, blur='motion' if split == 'shake' else None)

    truth_rows = []
    for i, r in enumerate(rows):
        _, low, high = printed_ref(r, spec)
        cell = {m['field']: move(m['box'], H) for m in marks if m.get('row') == i}
        value = changed[i]['written'] if i in changed else r['value']
        truth_rows.append({'code': r['code'], 'result': r['op'] + value, 'unit': r['unit'], 'low': low, 'high': high,
                           'boxes': cell, **({'handwritten': changed[i]} if i in changed else {}),
                           **({'stamped': [f for k, f in hit if k == i]} if any(k == i for k, _ in hit) else {})})
    with_time = '%H' in spec['date_fmt']
    fmt = '%Y-%m-%d %H:%M' if with_time else '%Y-%m-%d'
    return img, note['jpeg_quality'], {
        'layout': spec['id'], 'kind': kind, 'condition': condition, 'photo': note,
        'dates': {'sampled': sampled.strftime(fmt), 'reported': reported.strftime(fmt)},
        'patient': {k: who[k] for k in ('name', 'sex', 'age', 'id', 'phone') if any(k == f for line in spec['info'] for f, _ in line)},
        'pii': [{'type': m['type'], 'text': m['text'], 'poly': move(m['box'], H)} for m in marks if m.get('field') == 'pii'],
        'rows': truth_rows}


def plan(split):
    known = json.loads((ROOT / 'synth/layouts.json').read_text(encoding='utf-8'))
    kinds = ['CBC', 'BIO']
    if split == 'dev':
        return [(s, k, c) for c in CONDITIONS for s in known for k in kinds]
    if split == 'shake':   # 用过的九种版式各五张，血常规、生化轮着来
        every = known + [s for e in ('exam1', 'exam2') for s in json.loads((ROOT / f'data/{e}_layouts/layouts.json').read_text(encoding='utf-8'))]
        return [(s, kinds[(i + j) % 2], '模糊') for j in range(5) for i, s in enumerate(every)]
    unseen = json.loads((ROOT / 'data' / f'{split}_layouts' / 'layouts.json').read_text(encoding='utf-8'))
    out = []
    for i, c in enumerate(CONDITIONS):
        picks = known + [known[i % len(known)]]  # 每种情况 6 张见过的版式，血常规、生化各 3 张
        out += [(s, kinds[(i + j) % 2], c) for j, s in enumerate(picks)]
        out += [(s, k, c) for s in unseen for k in kinds]
    return out


def main(split):
    folder = ROOT / 'data' / split
    if split != 'dev' and (folder / 'truth.json').exists():
        raise SystemExit('考试卷已经生成过。按评分办法，它只生成一次、只测一次。')
    (folder / 'img').mkdir(parents=True, exist_ok=True)
    truth = []
    for n, (spec, kind, condition) in enumerate(plan(split), 1):
        rng = np.random.default_rng([SEED[split], n])
        img, quality, t = one(spec, kind, condition, split, rng)
        name = f'{split}_{n:03d}.jpg'
        data = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()
        (folder / 'img' / name).write_bytes(data)
        truth.append({'image': name, 'sha256': hashlib.sha256(data).hexdigest(), 'size': [img.shape[1], img.shape[0]], **t})
        print(name, spec['id'], kind, condition, f'{len(data) // 1024} KB', t['photo'])
    text = '[' + ',\n'.join(json.dumps(t, ensure_ascii=False) for t in truth) + ']\n'
    (folder / 'truth.json').write_text(text, encoding='utf-8', newline='\n')
    if split != 'dev':   # 记下出题时识别程序冻结在哪个版本、指纹是什么
        import subprocess

        from evaluate.run import fingerprint
        commit = subprocess.run(['git', 'rev-parse', FROZEN_AS[split] + '^{commit}'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        exam = {'frozen_commit': commit, 'fingerprint_when_drawn': fingerprint(), 'drawn_at': datetime.datetime.now().astimezone().isoformat(timespec='seconds')}
        (folder / 'exam.json').write_text(json.dumps(exam, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main(sys.argv[1])
