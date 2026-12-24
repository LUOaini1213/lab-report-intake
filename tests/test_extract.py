"""分列：不同版式、粘在一起的字、左右双栏、一项占两行、漏掉的行。"""
from conftest import CBC, HEAD, XS, by_code, sheet_tokens, token

from intake import extract


def got(rep, code):
    f = by_code(rep)[code]['fields']
    return f['result'].get('op', '') + f['result']['value'], f['unit']['value'], (f['ref']['low'], f['ref']['high'])


def test_plain_table_is_read_without_any_warning(build):
    rep = build()
    assert [r['code'] for r in rep['rows']] == ['WBC', 'NEUT%', 'NEUT#', 'RBC', 'HGB', 'HCT', 'MCV', 'MCH', 'MCHC', 'PLT']
    assert got(rep, 'WBC') == ('6.00', '10^9/L', ('3.5', '9.5'))
    assert got(rep, 'PLT') == ('98', '10^9/L', ('125', '350'))
    assert not [f['why'] for r in rep['rows'] for f in r['fields'].values() if f['why']]
    assert not rep['gaps']
    assert (rep['dates']['sampled']['value'], rep['dates']['reported']['value']) == ('2026-12-01 08:05', '2026-12-01 10:30')


def test_column_order_does_not_matter(build):
    """参考范围在结果前面、换一套表头用词，也要认得。"""
    order = [5, 2, 4, 0, 1, 3]
    head = [['检测项目', '英文代码', '测定值', '标志', '计量单位', '正常参考值'][j] for j in order]
    rows = [[r[j] for j in order] for r in CBC]
    xs = [100, 320, 480, 680, 1060, 1240]
    rep = build(sheet_tokens(rows, head, xs))
    assert got(rep, 'WBC') == ('6.00', '10^9/L', ('3.5', '9.5'))
    assert got(rep, 'PLT') == ('98', '10^9/L', ('125', '350'))
    assert by_code(rep)['PLT']['flag'] == 'L'


def test_two_halves_side_by_side(build):
    head = ['项目', '结果', '单位', '参考值'] * 2
    xs = [60, 330, 440, 570, 760, 1030, 1140, 1270]
    pick = lambda r: [r[0], r[2] + (' ' + r[3] if r[3] else ''), r[4], r[5]]
    rows = [pick(CBC[i]) + pick(CBC[i + 5]) for i in range(5)]
    rep = build(sheet_tokens(rows, head, xs))
    assert [r['code'] for r in rep['rows']] == ['WBC', 'NEUT%', 'NEUT#', 'RBC', 'HGB', 'HCT', 'MCV', 'MCH', 'MCHC', 'PLT']
    assert got(rep, 'HCT') == ('38.0', '%', ('35.0', '45.0'))
    assert by_code(rep)['PLT']['flag'] == 'L'


def test_name_on_one_line_values_on_the_next(build):
    tokens = [token('项目', 40, 200), token('结果', 40, 240), token('单位', 240, 240), token('参考范围', 460, 240)]
    y = 290
    for r in CBC:
        tokens += [token(f'{r[0]} {r[1]}', 40, y), token(r[2] + (' ' + r[3] if r[3] else ''), 40, y + 40), token(r[4], 240, y + 40), token(r[5], 460, y + 40)]
        y += 80
    rep = build(tokens + [token('采样：2026-12-01 08:05', 40, 100), token('报告：2026-12-01 10:30', 40, 140)])
    assert [r['code'] for r in rep['rows']] == ['WBC', 'NEUT%', 'NEUT#', 'RBC', 'HGB', 'HCT', 'MCV', 'MCH', 'MCHC', 'PLT']
    assert got(rep, 'MCH') == ('28.9', 'pg', ('27.0', '34.0'))


def test_glued_cells_are_pulled_apart():
    kinds = lambda s: [(p.kind, p.text) for p in extract.split(token(s, 0, 0))]
    assert kinds('3.21L10~12/L3.8～5.1') == [('number', '3.21'), ('arrow', 'L'), ('unit', '10~12/L'), ('range', '3.8~5.1')]
    assert kinds('白细胞计数11.2↑10^9/L3.5-9.5') == [('text', '白细胞计数'), ('number', '11.2'), ('arrow', '↑'), ('unit', '10^9/L'), ('range', '3.5-9.5')]
    assert kinds('NEUT%60.5') == [('text', 'NEUT%'), ('number', '60.5')]
    assert kinds('12.红细胞计数') == [('seq', '12'), ('text', '红细胞计数')]
    assert kinds('↓98') == [('arrow', '↓'), ('number', '98')]
    assert kinds('二氧化碳结合力CO2') == [('text', '二氧化碳结合力CO2')]
    assert kinds('TP68.0')[0][0] == 'text'


def test_words_in_a_cell_keep_their_place():
    a, b = extract.split(token('60.5%', 100, 0))
    assert (a.kind, b.kind) == ('number', 'unit') and a.x1 <= b.x0 + 1 and b.x1 > 160


def test_lost_row_is_reported(build):
    tokens = [t for t in sheet_tokens() if not 430 < t['box'][0][1] < 470]   # 第 4 行整行没识别出来
    rep = build(tokens)
    assert 'RBC' not in by_code(rep)
    assert len(rep['gaps']) == 1 and abs(rep['gaps'][0]['y'] - 465) < 30


def test_lost_first_row_is_reported(build):
    rep = build([t for t in sheet_tokens() if not 290 < t['box'][0][1] < 310])
    assert len(rep['gaps']) == 1


def test_lines_under_the_table_are_not_results(build):
    rep = build(sheet_tokens() + [token('备注：3.5-9.5 仅供参考 10', 100, 920)])
    assert len(rep['rows']) == len(CBC)


def test_without_a_header_every_result_needs_a_look(build):
    rep = build([t for t in sheet_tokens() if t['text'] not in HEAD])
    assert not rep['header_found'] and len(rep['rows']) == len(CBC)
    assert all(r['fields']['result']['why'] for r in rep['rows'])


def test_a_misread_header_word_is_still_understood(build):
    rep = build([{**t, 'text': '参号值'} if t['text'] == '参考范围' else t for t in sheet_tokens()])
    assert got(rep, 'WBC') == ('6.00', '10^9/L', ('3.5', '9.5')) and got(rep, 'PLT')[2] == ('125', '350')


def test_a_column_whose_header_is_lost_is_found_by_its_content(build):
    rep = build([t for t in sheet_tokens() if t['text'] not in ('参考范围', '单位')])
    assert got(rep, 'WBC') == ('6.00', '10^9/L', ('3.5', '9.5')) and got(rep, 'PLT') == ('98', '10^9/L', ('125', '350'))


def test_stray_words_do_not_move_the_columns(build):
    """印章上的字落在结果和单位之间，不能把整列的边界带偏。"""
    rep = build(sheet_tokens() + [token(c, 760 + 22 * i, 395 + 48 * i, score=.7) for i, c in enumerate('专用章')])
    assert got(rep, 'WBC')[0] == '6.00' and got(rep, 'HGB')[0] == '130' and got(rep, 'MCV') == ('84.4', 'fL', ('82.0', '100.0'))


def test_two_numbers_in_one_cell(build):
    rep = build(sheet_tokens(change={(4, 2): '130 118'}))
    assert by_code(rep)['HGB']['fields']['result']['why']


def test_xs_is_what_the_other_tests_think():
    assert len(HEAD) == len(XS) == len(CBC[0])
