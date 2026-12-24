"""个人信息：找得到、遮得住、送出去之前换得掉。"""
import numpy as np
from conftest import sheet_tokens, token

from intake import privacy


def found(tokens):
    r = privacy.find(tokens)
    return {(p['type'], p['text']) for p in r['pii'] if p['text']}, r


def test_find_all_kinds():
    pii, r = found(sheet_tokens())
    assert pii == {('name', '张样例'), ('id', '0000123456'), ('phone', '10012345678')}
    assert r['patient']['sex']['value'] == '女' and r['patient']['age']['value'] == '45岁'


def test_several_labels_in_one_piece():
    pii, r = found([token('姓名:李测试 性别:男 年龄:30岁 病历号:0000777225 电话:10007286376', 0, 0)])
    assert pii == {('name', '李测试'), ('id', '0000777225'), ('phone', '10007286376')}
    assert r['patient']['sex']['value'] == '男'


def test_labels_with_gaps_and_other_wordings():
    pii, r = found([token('姓　名：张样例', 0, 0), token('性 别：女', 300, 0), token('患者ID：0000123456', 0, 60), token('电话号码：10012345678', 400, 60)])
    assert pii == {('name', '张样例'), ('id', '0000123456'), ('phone', '10012345678')} and r['patient']['sex']['value'] == '女'
    pii, _ = found([token('受检者：李测试', 0, 0), token('档案号：0000777225', 300, 0)])
    assert pii == {('name', '李测试'), ('id', '0000777225')}


def test_unknown_label_is_covered_too():
    """考试时栽过的跟头："医保号"这个字头词表里没有，号码就露在图上。现在不认字头，表格外的长数字一律遮。"""
    from conftest import TODAY, evidence

    from intake import report
    tokens = [{**t, 'text': '参合证编码：0000123456'} if '门诊号' in t['text'] else t for t in sheet_tokens()]
    r = report.build(evidence(tokens), TODAY)
    assert ('id', '0000123456') in {(p['type'], p['text']) for p in r['pii']}
    assert not any('2026' in p['text'] for p in r['pii']), '日期不是号码'
    assert not any(300 <= p['box'][0][1] < 790 for p in r['pii']), '表格里的数不遮'


def test_label_and_value_apart():
    pii, _ = found([token('姓名', 0, 0), token('王演示', 100, 0), token('证件号：', 300, 0), token('000000199001010012', 420, 0)])
    assert pii == {('name', '王演示'), ('id', '000000199001010012')}


def test_name_printed_again_without_a_label():
    """条码下面、页脚又印了一遍姓名，旁边没有"姓名"两个字；识别还可能错一个字。"""
    r = privacy.find(sheet_tokens() + [token('张样例 女 45岁', 1000, 20), token('张祥例 自助机打印', 100, 990)])
    assert sum(p['type'] == 'name' for p in r['pii']) == 3


def test_ordinary_words_are_not_taken_for_the_name():
    r = privacy.find([token('姓名：李测试', 0, 0), token('合成样张仅供测试非真实报告', 0, 100)])
    assert len(r['pii']) == 1


def test_numbers_that_look_like_ids_are_hidden_even_without_a_label():
    pii, _ = found([token('10012345678', 0, 0), token('00000019900101001X', 0, 100)])
    assert pii == {('phone', '10012345678'), ('id', '00000019900101001X')}


def test_results_are_not_mistaken_for_ids():
    pii, _ = found([token(t, 0, 50 * i) for i, t in enumerate(['142', '3.5-9.5', '10^9/L', '2026-11-04 07:34', '白细胞计数'])])
    assert not pii


def test_everything_outside_the_table_is_covered_when_the_name_is_unclear():
    """没找准姓名时，不能装作没事：表格以外的字全部遮住。"""
    from intake import report
    from conftest import TODAY, evidence
    hidden = lambda tokens: sum(not p['text'] for p in report.build(evidence(tokens), TODAY)['pii'])
    assert hidden(sheet_tokens()) == 0
    no_name = [t for t in sheet_tokens() if '姓名' not in t['text']]
    faint = [{**t, 'score': .6} if '姓名' in t['text'] else t for t in sheet_tokens()]
    label_only = [{**t, 'text': '联系电话：'} if '联系电话' in t['text'] else t for t in sheet_tokens()]
    for tokens in (no_name, faint, label_only):
        boxes = [p['box'] for p in report.build(evidence(tokens), TODAY)['pii'] if not p['text']]
        assert len(boxes) >= 8 and not any(290 < b[0][1] < 760 for b in boxes), '表格里的字不遮'


def test_mask():
    assert privacy.mask('name', '张样例') == '张**'
    assert privacy.mask('phone', '10012345678') == '*******5678'
    assert privacy.mask('id', '123456') == '******'
    assert privacy.mask('name', None) is None


def test_scrub_before_sending():
    pii = [{'type': 'name', 'text': '张样例'}, {'type': 'id', 'text': '0000123456'}, {'type': 'phone', 'text': '10012345678'}]
    text = privacy.scrub('张样例的单子，号码0000123456，电话10012345678；另一位 李测试 男 30岁，10099998888', pii)
    for secret in ('张样例', '0000123456', '10012345678', '李测试', '10099998888'):
        assert secret not in text
    assert '[姓名]' in privacy.scrub('张祥例', pii)      # 识别错一个字也要遮
    assert privacy.scrub('姓名：赵虚构', []) == '[姓名]'
    assert privacy.scrub('白细胞计数 | 6.00 | 10^9/L | 3.5-9.5', pii) == '白细胞计数 | 6.00 | 10^9/L | 3.5-9.5'


def test_cover_really_paints_over():
    img = np.full((200, 400, 3), 255, np.uint8)
    img[95:105, 110:190] = 0
    box = [[100, 90], [200, 90], [200, 110], [100, 110]]
    out = privacy.cover(img, [box])
    assert (out[90:110, 100:200] == 70).all() and (out[:80] == 255).all()
    assert (img[95:105, 110:190] == 0).all()      # 原图不动
