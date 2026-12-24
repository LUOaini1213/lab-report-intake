"""把 results/ 里的数字写进 README 和 docs/scoring.md，把权限表写进 docs/permissions.md。

每个成绩都夹在 <!--n:名字--> 和 <!--/n--> 之间，名字对应 NUMBERS 里的一条；数从哪个文件哪个字段来，也在那里。
    python scripts/fill_docs.py           写
    python scripts/fill_docs.py --check   只比对，不一样就报错
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FILLED = ('README.md', 'docs/scoring.md')
MARK = re.compile(r'<!--n:([\w.]+)-->(.*?)<!--/n-->', re.S)


def load(name):
    return json.loads((ROOT / 'results' / name).read_text(encoding='utf-8'))


def numbers():
    """名字 -> (写出来的样子, 文件, 字段)。"""
    test, dev, fixed, only = load('score_exam2.json'), load('score_dev.json'), load('baseline_fixed_exam2.json'), load('baseline_model_exam2.json')
    first, first_fixed, after = load('first_exam/score.json'), load('first_exam/baseline_fixed.json'), load('score_exam1.json')
    shake, old = load('score_shake.json'), load('first_version.json')
    hapi, planted, checked = load('hapi.json'), load('mutation_check.json'), load('fhir_check.json')
    out = {}

    def put(name, text, file, path):
        out[name] = (text, 'results/' + file, path)

    pct = lambda x, d=1: f'{x * 100:.{d}f}%'
    span = lambda r, f: f'{f(r["ci95"][0])} 到 {f(r["ci95"][1])}'
    for who, data, file in (('our', test, 'score_exam2.json'), ('dev', dev, 'score_dev.json'), ('fix', fixed, 'baseline_fixed_exam2.json'), ('llm', only, 'baseline_model_exam2.json'),
                            ('first', first, 'first_exam/score.json'), ('firstfix', first_fixed, 'first_exam/baseline_fixed.json'), ('after', after, 'score_exam1.json'),
                            ('shake', shake, 'score_shake.json'), ('old2', {**old['exam2'], 'groups': {}}, 'first_version.json'), ('oldshake', {**old['shake'], 'groups': {}}, 'first_version.json')):
        for part, s, path in [('all', data['all'], 'all')] + ([('same', data['same_sheets'], 'same_sheets')] if 'same_sheets' in data else []) + [(k, data['groups'][g], f'groups.{g}') for k, g in
                                                             (('seen', '见过的版式'), ('new', '没见过的版式'), ('clear', '清楚'), ('skew', '歪斜'), ('blur', '模糊'), ('shade', '阴影'), ('stamp', '盖章遮挡'), ('pen', '手写改数')) if g in data['groups']]:
            p, path = f'{who}.{part}', {'old2': 'exam2.', 'oldshake': 'shake.'}.get(who, '') + path
            put(p + '.sheets', str(s['sheets']), file, path + '.sheets')
            put(p + '.fields', f"{s['fields']:,}", file, path + '.fields')
            put(p + '.silent', str(s['silent_errors']), file, path + '.silent_errors')
            put(p + '.silent_sheets', str(s['silent_sheets']), file, path + '.silent_sheets')
            put(p + '.per1000', f"{s['silent_per_1000']['value']:.1f}", file, path + '.silent_per_1000.value')
            put(p + '.per1000_ci', span(s['silent_per_1000'], lambda x: f'{x:.1f}'), file, path + '.silent_per_1000.ci95')
            put(p + '.right', pct(s['read_right']['value']), file, path + '.read_right.value')
            put(p + '.right_ci', span(s['read_right'], pct), file, path + '.read_right.ci95')
            put(p + '.look', pct(s['need_look']['value']), file, path + '.need_look.value')
            put(p + '.look_ci', span(s['need_look'], pct), file, path + '.need_look.ci95')
            put(p + '.looks_per_sheet', str(s['looks_per_sheet']), file, path + '.looks_per_sheet')
            put(p + '.caught', str(s['caught_errors']), file, path + '.caught_errors')
            put(p + '.refused', str(s.get('refused_sheets', 0)), file, path + '.refused_sheets')
            put(p + '.lost_rows', str(s['lost_rows']), file, path + '.lost_rows')
            put(p + '.given', str(s['sheets'] - s.get('refused_sheets', 0)), file, path + '.refused_sheets')
            if s.get('silent_sheets_upper95'):
                put(p + '.upper', pct(s['silent_sheets_upper95'], 0), file, path + '.silent_sheets_upper95')
            if s.get('right_when_given') is not None:
                put(p + '.given_right', pct(s['right_when_given']), file, path + '.right_when_given')
                put(p + '.given_look', pct(s['look_when_given']), file, path + '.look_when_given')
    for i, (label, v) in enumerate(test['variants'].items()):
        for k, f in (('silent_errors', str), ('read_right', None), ('need_look', None)):
            x = v[k]
            put(f'cut{i}.{ {"silent_errors": "silent", "read_right": "right", "need_look": "look"}[k] }', str(x) if f else pct(x['value']), 'score_exam2.json', f'variants.{label}.{k}')
    for i, (label, v) in enumerate(shake['variants'].items()):
        put(f'cutshake{i}.silent', str(v['silent_errors']), 'score_shake.json', f'variants.{label}.silent_errors')
    put('first.leaks', str(first['privacy']['leaks_in_picture']), 'first_exam/score.json', 'privacy.leaks_in_picture')
    pv = test['privacy']
    for k in ('places_printed', 'sent_to_model', 'leaks_sent_to_model', 'rows_if_all_were_sent', 'leaks_if_all_rows_were_sent', 'leaks_in_shown_text', 'leaks_in_picture'):
        put('privacy.' + k, f'{pv[k]:,}', 'score_exam2.json', 'privacy.' + k)
    for k in ('wall_median', 'wall_p95', 'cpu_median'):
        put('time.' + k, f"{test['time'][k]:.0f}", 'score_exam2.json', 'time.' + k)
    for k in ('asked', 'fields_filled', 'fields_filled_right'):
        put('model.' + k, str(test['model'][k]), 'score_exam2.json', 'model.' + k)
    put('model.seconds', f"{test['model']['seconds_median'] or 0:.0f}", 'score_exam2.json', 'model.seconds_median')
    put('llm.all.lost_fields', str(only['all']['lost_rows'] * 4), 'baseline_model_exam2.json', 'all.lost_rows，每行 4 个字段')
    put('fix.refused.silent', str(fixed['on_sheets_we_refused']['silent_errors']), 'baseline_fixed_exam2.json', 'on_sheets_we_refused.silent_errors')
    put('fix.given.silent', str(fixed['all']['silent_errors'] - fixed['on_sheets_we_refused']['silent_errors']), 'baseline_fixed_exam2.json', 'all.silent_errors 减去 on_sheets_we_refused.silent_errors')
    put('handwritten', str(test['handwritten']), 'score_exam2.json', 'handwritten')
    put('llm.seconds', f"{only['time']['median']:.0f}", 'baseline_model_exam2.json', 'time.median')
    for k in ('name', 'id', 'phone'):
        put(f'patient.{k}', f"{test['patient'][k]['right']}/{test['patient'][k]['printed']}", 'score_exam2.json', f'patient.{k}')
    for name, data, file in (('patient', test, 'score_exam2.json'), ('patientshake', shake, 'score_shake.json')):
        put(name + '.quiet', str(sum(v['silent'] for v in data['patient'].values())), file, 'patient.*.silent')
        put(name + '.quiet_given', str(sum(v['silent_when_given'] for v in data['patient'].values())), file, 'patient.*.silent_when_given')
    first = hapi['first_time']
    put('hapi.server', hapi['server'], 'hapi.json', 'server')
    put('hapi.version', hapi['fhir_version'], 'hapi.json', 'fhir_version')
    put('hapi.sheets', str(first['sheets']), 'hapi.json', 'first_time.sheets')
    put('hapi.values', f"{first['values_compared']:,}", 'hapi.json', 'first_time.values_compared')
    put('hapi.differences', str(len(first['differences'])), 'hapi.json', 'first_time.differences')
    put('hapi.created', f"{sum(first['created'].values()):,}", 'hapi.json', 'first_time.created')
    put('hapi.again', str(sum(hapi['second_time']['created'].values())), 'hapi.json', 'second_time.created')
    put('hapi.checked', str(hapi['validated_against_r4']['resources']), 'hapi.json', 'validated_against_r4.resources')
    put('hapi.errors', str(hapi['validated_against_r4']['error'] + hapi['validated_against_r4']['fatal']), 'hapi.json', 'validated_against_r4.error')
    put('hapi.warnings', str(hapi['validated_against_r4']['warning']), 'hapi.json', 'validated_against_r4.warning')
    put('fhir.resources', f"{checked['resources']:,}", 'fhir_check.json', 'resources')
    put('fhir.problems', str(checked['problems']), 'fhir_check.json', 'problems')
    over, timing = load('overwrite.json')['changed'], load('timing.json')
    left = load('overwrite.json')['untouched']
    put('over.left', str(left['numbers']), 'overwrite.json', 'untouched.numbers')
    put('over.false', str(left['noticed']), 'overwrite.json', 'untouched.noticed')
    put('over.numbers', str(over['numbers']), 'overwrite.json', 'changed.numbers')
    put('over.noticed', str(over['noticed']), 'overwrite.json', 'changed.noticed')
    put('over.quiet_wrong', str(over['quiet_and_wrong']), 'overwrite.json', 'changed.quiet_and_wrong')
    put('time.rerun', f"{timing['rerun_minutes']:.0f}", 'timing.json', 'rerun_minutes')
    put('planted', str(planted['planted']), 'mutation_check.json', 'planted')
    put('planted.caught', str(planted['caught']), 'mutation_check.json', 'caught')
    return out


def filled(text, table):
    def one(m):
        if m[1] not in table:
            raise SystemExit(f'说明里的 {m[1]} 没有对应的数')
        return f'<!--n:{m[1]}-->{table[m[1]][0]}<!--/n-->'
    return MARK.sub(one, text)


def permissions():
    from intake import roles
    return ('# 三种角色各能做什么\n\n这张表由 `intake/roles.py` 生成，界面和接口用的是同一份；测试会让每个角色把每件事都试一遍。\n\n' + roles.table() +
            '\n\n几条补充：\n\n- 同一张单子，录入和复核不能是同一个人。\n- 复核的人不能改数，有错只能退回。\n- 管理员看不到检验单，也看不到姓名和号码的明文；按人删除时看到的是打过码的。\n- 看明文每次都要写原因，原因里如果写了姓名、号码，存之前会先遮掉。\n')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    check = '--check' in sys.argv
    table = numbers()
    want = {ROOT / 'docs/permissions.md': permissions(), **{ROOT / f: filled((ROOT / f).read_text(encoding='utf-8'), table) for f in FILLED}}
    for path, text in want.items():
        same = path.exists() and path.read_text(encoding='utf-8') == text
        if check and not same:
            raise SystemExit(f'{path.name} 和结果对不上，跑一下 scripts/fill_docs.py')
        if not same:
            path.write_text(text, encoding='utf-8', newline='\n')
            print('写了', path.name)
