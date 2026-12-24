"""项目名对照：认得的认对，差一点的给候选但说没把握，两头都像的不猜。"""
from conftest import sheet_tokens

from intake import names


def test_exact():
    for text, code in [('白细胞计数', 'WBC'), ('白细胞(WBC)', 'WBC'), ('WBC 白细胞总数', 'WBC'), ('谷丙转氨酶', 'ALT'), ('γ-谷氨酰转肽酶', 'GGT'), ('NEUT%', 'NEUT%'), ('MON0%', 'MONO%'),
                       ('氯(CI)', 'CL'), ('高密度脂蛋白胆固醇（HDL-C)', 'HDL-C'), ('*葡萄糖', 'GLU'), ('尿素氮', 'BUN'), ('尿素', 'UREA'), ('超敏C反应蛋白', 'HSCRP'), ('嗜酸粒细胞比率', 'EO%')]:
        assert names.look_up(text) == (code, 'exact'), text


def test_one_wrong_word_is_only_a_suggestion():
    assert names.look_up('平均血小板体枳') == ('MPV', 'close')
    assert names.resolve(['平均血小板体枳'], 'fL') == ('MPV', False, 'close')


def test_does_not_guess_between_two_items():
    # 嗜酸、嗜碱只差一个字；直接、间接也只差一个字
    assert names.look_up('嗜?性粒细胞百分比') == (None, None)
    assert names.look_up('?接胆红素') == (None, None)


def test_name_and_abbreviation():
    assert names.resolve(['赠碱性粒细胞百分比', 'BASO%'], '%') == ('BASO%', True, '')
    assert names.resolve(['中性粒细胞百分比', 'LYMPH%'], '%')[1:] == (False, 'conflict')
    assert names.resolve(['神秘项目'], '%') == (None, False, 'unknown')


def test_a_longer_name_is_not_cut_down_to_a_known_one(build):
    """"白蛋白/肌酐比值"不是白蛋白，认不出就要人看，不能悄悄当成白蛋白。"""
    assert names.look_up('白蛋白/肌酐比值')[1] != 'exact'
    assert names.resolve(['白蛋白', '肌酐比值'], 'mg/L')[1] is False
    rep = build(sheet_tokens(change={(9, 0): '血小板聚集率', (9, 1): ' '}))
    assert [r['fields']['item']['why'] for r in rep['rows'] if '聚集' in r['fields']['item']['text']] == [['name_close']]


def test_same_word_two_items_needs_the_unit():
    assert names.resolve(['红细胞分布宽度'], '%') == ('RDW-CV', True, '')
    assert names.resolve(['红细胞分布宽度'], 'fL') == ('RDW-SD', True, '')
    assert names.resolve(['红细胞分布宽度'], None)[1] is False
    assert names.resolve(['中性粒细胞'], '10^9/L') == ('NEUT#', True, '')


def test_no_alias_points_to_two_items():
    seen = {}
    for item in names.ITEMS:
        for a in item['aliases'] + item['abbrs']:
            assert seen.setdefault(names.key(a), item['code']) == item['code'], a
