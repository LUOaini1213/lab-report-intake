"""数、单位、范围、日期：认得的要认对，含糊的要说没把握。"""
import pytest

from intake import parse


@pytest.mark.parametrize('text,want', [
    ('10^9/L', '10^9/L'), ('×10^9/L', '10^9/L'), ('10~9/L', '10^9/L'), ('10*9/L', '10^9/L'), ('x109/L', '10^9/L'), ('X10^9/1', '10^9/L'),
    ('10^12/L', '10^12/L'), ('×1012/L', '10^12/L'), ('10*12/L', '10^12/L'), ('mmo1/L', 'mmol/L'), ('umol/L', 'μmol/L'), ('µmol/L', 'μmol/L'),
    ('U/L', 'U/L'), ('IU/L', 'IU/L'), ('1U/L', 'IU/L'), ('g/L', 'g/L'), ('mg/L', 'mg/L'), ('fl', 'fL'), ('pg', 'pg'), ('％', '%'), ('L/L', 'L/L')])
def test_unit(text, want):
    assert parse.unit(text) == (want, True)


def test_unit_with_lost_power_is_not_trusted():
    for text in ('×10/L', 'X10°/L', '10?/L'):
        assert parse.unit(text) == ('10^?/L', False)
    assert parse.unit('8/L') == (None, False)
    assert parse.unit('pmol/L') == (None, False)


@pytest.mark.parametrize('text,want', [('5.23', ('', '5.23', True)), ('<0.5', ('<', '0.5', True)), ('＜0.5', ('<', '0.5', True)), ('142', ('', '142', True)), (' 6. 10', ('', '6.10', True)),
                                       ('5·23', ('', '5.23', False)), ('1O2', ('', '102', False)), ('l5.2', ('', '15.2', False))])
def test_value(text, want):
    assert parse.value(text) == want


@pytest.mark.parametrize('text', ['11.2↑', '144.8144.7', '阴性', '', '3.5-9.5', '1.2.3'])
def test_not_a_value(text):
    assert parse.value(text) is None


@pytest.mark.parametrize('text,want', [('3.5-9.5', ('3.5', '9.5', True)), ('3.5--9.5', ('3.5', '9.5', True)), ('(3.5～9.5)', ('3.5', '9.5', True)), ('3.5—9.5', ('3.5', '9.5', True)), ('0-5.2', ('0', '5.2', True)),
                                       ('<5.2', (None, '5.2', True)), ('≤5.2', (None, '5.2', True)), ('>1.0', ('1.0', None, True)), ('(>1.0)', ('1.0', None, True)), ('9.5-3.5', ('9.5', '3.5', False)),
                                       ('3.5至9.5', ('3.5', '9.5', True)), ('3.5 到 9.5', ('3.5', '9.5', True)), ('小于5.2', (None, '5.2', True)), ('不低于1.0', ('1.0', None, True)), ('5.2以下', (None, '5.2', True)), ('1.0 以上', ('1.0', None, True))])
def test_range(text, want):
    assert parse.ref_range(text) == want


@pytest.mark.parametrize('text,want', [('采样时间：2026-11-0407:34', '2026-11-04 07:34'), ('2026/11/04 07:34', '2026-11-04 07:34'), ('2026年11月4日 7:34', '2026-11-04 07:34'), ('2026-11-04', '2026-11-04'),
                                       ('2026.11.04 07：34', '2026-11-04 07:34'), ('2026-11-04 07:34:25', '2026-11-04 07:34')])
def test_date(text, want):
    assert parse.date(text)[0] == want


def test_bad_date():
    assert parse.date('2026-13-04 07:34') is None
    assert parse.date('0000539735') is None
