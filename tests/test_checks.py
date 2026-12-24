"""检查：该提醒的提醒，不该提醒的别烦人。"""
from conftest import CBC, by_code, sheet_tokens, token

from intake import checks


def why(rep, code, field='result'):
    return by_code(rep)[code]['fields'][field]['why']


def test_arithmetic_catches_a_misread_digit(build):
    rep = build(sheet_tokens(change={(3, 2): '4.80'}))   # 红细胞 4.50 读成 4.80
    assert 'sum' in why(rep, 'RBC')
    assert 'sum' not in why(rep, 'WBC')


def test_arithmetic_can_be_switched_off(build):
    assert not why(build(sheet_tokens(change={(3, 2): '4.80'}), use_arithmetic=False), 'RBC')


def test_rounding_alone_does_not_trip_the_arithmetic():
    rows = lambda **v: [{'code': c, 'fields': {'result': {'value': x, 'op': ''}, 'unit': {'value': '%' if c == 'HCT' else ''}}} for c, x in v.items()]
    assert checks.arithmetic(rows(ALB='44.6', GLB='27.5', TP='72.2')) [0] == set()      # 44.64 + 27.54 = 72.18
    assert checks.arithmetic(rows(ALB='44.6', GLB='27.5', TP='72.9'))[0] == {'ALB', 'GLB', 'TP'}
    assert checks.arithmetic(rows(DBIL='4.2', IBIL='9.9', TBIL='14.1'))[0] == set()


def test_arithmetic_understands_both_ways_to_print_hematocrit(build):
    rep = build(sheet_tokens(change={(5, 2): '0.380', (5, 4): 'L/L', (5, 5): '0.35-0.45'}))
    assert not why(rep, 'HCT') and not why(rep, 'MCHC')


def test_arithmetic_clears_a_faint_but_right_number(build):
    rep = build(sheet_tokens(change={(3, 2): {'score': .6}}))    # 识别分低，但账对得上
    assert not why(rep, 'RBC') and by_code(rep)['RBC']['confirmed']


def test_arithmetic_never_clears_pen_marks(build):
    rep = build(sheet_tokens(change={(3, 2): {'color': .2}}))
    assert why(rep, 'RBC') == ['ink']


def test_pen_marks(build):
    cell = lambda **k: why(build(sheet_tokens(change={(9, 2): k})), 'PLT')
    assert cell(color=.015) == ['ink'] and cell(strike=.5) == ['strike'] and cell(uneven=1.25) == ['uneven'] and cell(thick=1.5) == ['uneven']
    assert cell(color=.001) == [] and cell(strike=.2) == [] and cell(uneven=1.1) == [] and cell(thick=1.2) == []


def test_blurry_photo_does_not_fake_a_strike():
    from conftest import TODAY, evidence
    from intake import report
    ev = {**evidence(sheet_tokens(change={(9, 2): {'strike': .7, 'thick': 1.7}})), 'sharpness': 30.0}
    assert by_code(report.build(ev, TODAY))['PLT']['fields']['result']['why'] == []


def test_faint_number_outside_any_sum_needs_a_look(build):
    assert why(build(sheet_tokens(change={(9, 2): {'score': .6}})), 'PLT') == ['low_score']


def test_second_reading_that_differs(build):
    rep = build(sheet_tokens(change={(9, 2): {'again': [['98', .9], ['93', .9]]}}))
    assert why(rep, 'PLT') == ['reads_differ']


def test_arrow_and_number_must_agree(build):
    assert why(build(sheet_tokens(change={(9, 2): '981'})), 'PLT') == ['arrow_mismatch']     # ↓98 读成 981，箭头却朝下
    assert 'no_arrow' in why(build(sheet_tokens(change={(0, 2): '16.00'})), 'WBC')
    assert 'arrow_mismatch' in why(build(sheet_tokens(change={(0, 3): '↑'})), 'WBC')


def test_no_arrow_warning_when_the_sheet_prints_none(build):
    rep = build(sheet_tokens(change={(9, 3): ' '}))
    assert why(rep, 'PLT') == []


def test_arrow_glued_to_the_number_is_not_a_one(build):
    """98↓ 读成 981，三遍都一样、把握很高，只有末尾那个空露了馅。"""
    f = by_code(build(sheet_tokens(change={(9, 2): {'text': '981', 'gaps': [.1, .5]}, (9, 3): ' '})))['PLT']
    assert f['fields']['result']['value'] == '98' and f['fields']['result']['why'] == ['tail_arrow'] and f['flag'] == '?'
    f = by_code(build(sheet_tokens(change={(9, 2): {'text': '181', 'gaps': [.1, .15]}, (9, 3): ' '})))['PLT']
    assert f['fields']['result']['value'] == '181' and not f['fields']['result']['why']
    f = by_code(build(sheet_tokens(change={(9, 2): {'text': '211', 'gaps': [.1, .35]}, (9, 3): ' '})))['PLT']   # 两个 1 本来就隔得开些
    assert f['fields']['result']['value'] == '211' and not f['fields']['result']['why']


def test_arrow_in_front_of_the_number_is_not_a_one(build):
    f = by_code(build(sheet_tokens(change={(9, 2): {'text': '198', 'gaps': [.6, .1]}, (9, 3): ' '})))['PLT']['fields']['result']
    assert f['value'] == '98' and f['why'] == ['tail_arrow']
    f = by_code(build(sheet_tokens(change={(9, 2): {'text': '198', 'gaps': [.2, .1]}, (9, 3): ' '})))['PLT']['fields']['result']
    assert f['value'] == '198' and not f['why']
    # 11 开头的数本来就空得开：在范围里就不动它，不在范围里才怀疑
    f = by_code(build(sheet_tokens(change={(4, 2): {'text': '119', 'gaps': [.6, .1]}}), use_arithmetic=False))['HGB']['fields']['result']
    assert f['value'] == '119' and not f['why']


def test_one_smudged_arrow_means_the_sheet_prints_arrows(build):
    """有一个箭头糊成了 1，说明这张单子是印箭头的；别的偏高偏低却没看到箭头，也要看。"""
    rep = build(sheet_tokens(change={(9, 2): {'text': '981', 'gaps': [.1, .5]}, (9, 3): ' ', (0, 2): '16.00'}))
    assert 'no_arrow' in why(rep, 'WBC')


def test_two_of_three_readings_settle_a_smudged_unit(build):
    f = by_code(build(sheet_tokens(change={(4, 4): {'text': '8/L', 'again': [['g/L', .9], ['g/L', .9]]}})))['HGB']['fields']['unit']
    assert f['value'] == 'g/L' and not f['why']
    f = by_code(build(sheet_tokens(change={(4, 4): {'text': '8/L', 'again': [['g/L', .9], ['8/', .9]]}})))['HGB']['fields']['unit']
    assert f['value'] == 'g/L' and f['why'] == ['reads_differ']


def test_lost_decimal_point(build):
    assert 'decimal' in why(build(sheet_tokens(change={(6, 2): '844'})), 'MCV')
    assert 'decimal' in why(build(sheet_tokens(change={(0, 2): '6'})), 'WBC')          # 6.00 读成 6，还在范围里也要看
    assert 'decimal' in why(build(sheet_tokens(change={(1, 2): '060'})), 'NEUT%')
    assert 'decimal' not in why(build(), 'HGB') + why(build(), 'PLT')                   # 血红蛋白、血小板本来就是整数


def test_lost_decimal_points_that_still_add_up(build):
    """11.8 = 4.3 + 7.5 三个小数点一起丢，118 = 43 + 75 照样对得上账，不能因此放过。"""
    rows = [['总胆红素', 'TBIL', '118', '', 'μmol/L', '0-26'], ['直接胆红素', 'DBIL', '43', '', 'μmol/L', '0-8'], ['间接胆红素', 'IBIL', '75', '', 'μmol/L', '0-18'],
            ['钾', 'K', '41', '', 'mmol/L', '35-53'], ['钠', 'Na', '141', '', 'mmol/L', '137-147']]
    rep = build(sheet_tokens(rows))
    assert all('decimal' in why(rep, c) for c in ('TBIL', 'DBIL', 'IBIL', 'K')) and not why(rep, 'NA')
    assert 'range_bad' in why(rep, 'K', 'ref') and not why(rep, 'NA', 'ref')


def test_range_that_lost_both_decimal_points(build):
    """137.0-147.0 读成 1370-1470：上下限一起丢了小数点，自己看着还挺像样，要和这个项目常见的范围比才露馅。"""
    assert why(build(sheet_tokens(change={(5, 5): '350-450'})), 'HCT', 'ref') == ['range_odd', 'far']
    rows = [['总蛋白', 'TP', '72.0', '', 'g/L', '650-850'], ['总胆红素', 'TBIL', '13.2', '', 'μmol/L', '0-210'], ['胆固醇', 'TC', '4.10', '', 'mmol/L', '<52'], ['白蛋白', 'ALB', '45.0', '', 'g/L', '40.0-55.0'],
            ['高密度脂蛋白胆固醇', 'HDL-C', '1.20', '', 'mmol/L', '>1.0'], ['肌酐', 'CREA', '60', '', 'μmol/L', '41-81']]
    rep = build(sheet_tokens(rows))
    assert [c for c in ('TP', 'TBIL', 'TC', 'ALB', 'HDL-C', 'CREA') if 'range_odd' in why(rep, c, 'ref')] == ['TP', 'TBIL', 'TC']


def test_usual_range_never_decides_high_or_low(build):
    """单子上印的范围和常见的不一样时，照单子上的比。"""
    r = by_code(build(sheet_tokens(change={(9, 2): '98', (9, 3): ' ', (9, 5): '80-300'})))['PLT']
    assert r['level'] == 'N' and not r['fields']['ref']['why']


def test_unit_beside_an_unknown_item_is_not_taken_on_trust(build):
    rep = build(sheet_tokens(change={(9, 0): '神秘指标', (9, 1): ' '}))
    assert by_code(rep)[None]['fields']['unit']['why'] == ['unit_unchecked']


def test_impossible_and_far(build):
    assert 'impossible' in why(build(sheet_tokens(change={(3, 2): '45.0'})), 'RBC')
    rep = build(sheet_tokens(change={(9, 2): '12'}))
    assert 'far' in why(rep, 'PLT') and 'far' in why(rep, 'PLT', 'ref')     # 错的也可能是范围，两格都看


def test_unit_must_fit_the_item(build):
    assert why(build(sheet_tokens(change={(4, 4): 'mmol/L'})), 'HGB', 'unit') == ['unit_not_usual']


def test_unreadable_unit_is_filled_in_but_flagged(build):
    f = by_code(build(sheet_tokens(change={(0, 4): {'text': '×10/L', 'again': [['×10/L', .9], ['×10?/L', .9]]}})))['WBC']['fields']['unit']
    assert f['value'] == '10^9/L' and f['why'] == ['unit_guess']


def test_enlarged_power_settles_the_unit(build):
    f = by_code(build(sheet_tokens(change={(0, 4): {'text': '×10/L', 'power': [['9', .99]]}})))['WBC']['fields']['unit']
    assert f['value'] == '10^9/L' and not f['why']
    f = by_code(build(sheet_tokens(change={(0, 4): {'text': '×10/L', 'power': [['9', .5]]}})))['WBC']['fields']['unit']
    assert f['why'] == ['unit_guess']


def test_range_upside_down(build):
    assert 'range_bad' in why(build(sheet_tokens(change={(4, 5): '150-115'})), 'HGB', 'ref')
    assert 'range_bad' in why(build(sheet_tokens(change={(0, 5): '3.5-95'})), 'WBC', 'ref')


def test_same_item_twice(build):
    rows = CBC + [['血小板计数', 'PLT', '120', '↓', '10^9/L', '125-350']]
    rep = build(sheet_tokens(rows))
    assert sum('dup' in r['fields']['item']['why'] for r in rep['rows']) == 2


def test_strange_name_is_flagged(build):
    f = by_code(build(sheet_tokens(change={(9, 0): '神秘指标', (9, 1): ' '})))[None]['fields']['item']
    assert f['why'] == ['name_unknown']


def test_dates(build):
    swap = [t if '时间' not in t['text'] else token(t['text'].replace('10:30', '07:30'), t['box'][0][0], t['box'][0][1]) for t in sheet_tokens()]
    assert 'date_order' in build(swap)['dates']['reported']['why']
    late = [t if '时间' not in t['text'] else token(t['text'].replace('2026-12-01', '2027-12-01'), t['box'][0][0], t['box'][0][1]) for t in sheet_tokens()]
    assert 'date_future' in build(late)['dates']['sampled']['why']
    old = [t if '时间' not in t['text'] else token(t['text'].replace('2026-12', '2025-12'), t['box'][0][0], t['box'][0][1]) for t in sheet_tokens()]
    assert 'date_old' in build(old)['dates']['sampled']['why']
    gone = [t for t in sheet_tokens() if '采样' not in t['text']]
    assert build(gone)['dates']['sampled']['why'] == ['date_missing']


def test_date_read_differently_the_second_time(build):
    tokens = [t for t in sheet_tokens() if '报告时间' not in t['text']] + [token('报告时间：2026-12-01 10:30', 700, 860, again=[['报告时间：2026-12-07 10:30', .95], ['报告时间：2026-12-01 10:30', .95]])]
    f = build(tokens)['dates']['reported']
    assert f['value'] == '2026-12-01 10:30' and f['why'] == ['reads_differ']


def test_report_time_wins_over_review_time(build):
    tokens = [t for t in sheet_tokens() if '报告时间' not in t['text']] + [token('审核时间：2026-12-01 10:20', 100, 830), token('报告时间：2026-12-01 10:30', 700, 880)]
    d = build(tokens)['dates']
    assert d['reported']['value'] == '2026-12-01 10:30' and d['sampled']['value'] == '2026-12-01 08:05'


def test_time_without_its_colon_is_kept_but_flagged(build):
    tokens = [t for t in sheet_tokens() if '报告时间' not in t['text']] + [token('报告时间：2026年12月01日1030', 700, 860)]
    f = build(tokens)['dates']['reported']
    assert f['value'] == '2026-12-01 10:30' and f['why'] == ['low_score']


def test_date_and_time_read_as_two_pieces(build):
    tokens = [t for t in sheet_tokens() if '报告时间' not in t['text']] + [token('报告时间：2026-12-01', 700, 860), token('10:30', 1050, 860)]
    assert build(tokens)['dates']['reported']['value'] == '2026-12-01 10:30'


def test_level_only_compares_with_the_printed_range():
    assert checks.level('9.5', '3.5', '9.5') == 'N'
    assert checks.level('9.51', '3.5', '9.5') == 'H'
    assert checks.level('3.4', '3.5', '9.5') == 'L'
    assert checks.level('5', None, '5.2') == 'N'
    assert checks.level('5', None, None) is None
