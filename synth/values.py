"""给一张合成单子编数值。

血常规和生化里有些项目是互相算出来的（比如 MCH = 血红蛋白 ÷ 红细胞）。
这里先用没取整的数把关系算好，再各自四舍五入，和仪器打印的做法一样。
"""
import json
import pathlib
from decimal import ROUND_HALF_UP, Decimal

REF = json.loads((pathlib.Path(__file__).parent / 'ref_ranges.json').read_text(encoding='utf-8'))['items']

CBC = ['WBC', 'NEUT%', 'LYMPH%', 'MONO%', 'EO%', 'BASO%', 'NEUT#', 'LYMPH#', 'MONO#', 'EO#', 'BASO#', 'RBC', 'HGB',
       'HCT', 'MCV', 'MCH', 'MCHC', 'RDW-CV', 'RDW-SD', 'PLT', 'MPV', 'PDW', 'PCT', 'P-LCR']
BIO = ['ALT', 'AST', 'GGT', 'ALP', 'TBIL', 'DBIL', 'IBIL', 'TP', 'ALB', 'GLB', 'A/G', 'UREA', 'CREA', 'UA', 'GLU',
       'TC', 'TG', 'HDL-C', 'LDL-C', 'K', 'NA', 'CL', 'CA', 'P', 'MG', 'CK', 'LDH', 'CO2']
UNIT = {'RBC': '10^12/L', 'HGB': 'g/L', 'HCT': '%', 'MCV': 'fL', 'MCH': 'pg', 'MCHC': 'g/L', 'RDW-CV': '%', 'RDW-SD': 'fL',
        'MPV': 'fL', 'PDW': 'fL', 'PCT': '%', 'P-LCR': '%', 'CRP': 'mg/L', 'HSCRP': 'mg/L', 'TP': 'g/L', 'ALB': 'g/L',
        'GLB': 'g/L', 'A/G': '', 'TBIL': 'μmol/L', 'DBIL': 'μmol/L', 'IBIL': 'μmol/L', 'CREA': 'μmol/L', 'UA': 'μmol/L'}


def unit_of(code):
    if code in UNIT:
        return UNIT[code]
    if code.endswith('%'):
        return '%'
    if code in ('WBC', 'PLT') or code.endswith('#'):
        return '10^9/L'
    return 'U/L' if code in ('ALT', 'AST', 'GGT', 'ALP', 'CK', 'LDH') else 'mmol/L'


def rnd(x, dec):
    return str(Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-dec), ROUND_HALF_UP))


def cbc(rng, sex):
    kind = rng.choice(['normal', 'infection', 'anemia', 'low_platelet', 'viral'], p=[.4, .2, .2, .1, .1])
    u = rng.uniform
    v = {'WBC': u(10.2, 19) if kind == 'infection' else u(2.4, 3.9) if kind == 'viral' else u(4, 9.2)}
    neut = u(78, 91) if kind == 'infection' else u(30, 45) if kind == 'viral' else u(48, 70)
    mono, eo, baso = u(3.5, 9.5), u(0.3, 5), u(0.1, 0.9)
    if kind == 'infection':
        mono, eo = u(2, 5), u(0, 1)
    pct = {'NEUT': neut, 'MONO': mono, 'EO': eo, 'BASO': baso, 'LYMPH': max(3.0, 100 - neut - mono - eo - baso)}
    total = sum(pct.values())
    for k, p in pct.items():
        v[k + '%'] = p / total * 100
        v[k + '#'] = v['WBC'] * p / total
    v['RBC'] = u(4.4, 5.7) if sex == 'M' else u(3.9, 5.0)
    v['MCV'] = u(84, 98)
    mchc = u(320, 350)
    if kind == 'anemia':
        v['RBC'], v['MCV'], mchc = u(2.6, 4.2), u(64, 90), u(290, 330)
    v['MCHC'] = mchc
    v['HCT'] = v['RBC'] * v['MCV'] / 10
    v['MCH'] = v['MCV'] * mchc / 1000
    v['HGB'] = v['RBC'] * v['MCH']
    v['RDW-CV'] = u(15, 21) if kind == 'anemia' else u(11.8, 14.4)
    v['RDW-SD'] = v['RDW-CV'] * v['MCV'] / 28
    v['PLT'] = u(28, 118) if kind == 'low_platelet' else u(140, 380)
    v['MPV'] = u(7.5, 12)
    v['PCT'] = v['PLT'] * v['MPV'] / 10000
    v['PDW'] = u(9.5, 17.5)
    v['P-LCR'] = u(15, 45)
    v['CRP'] = u(12, 120) if kind == 'infection' else u(0.2, 9)
    v['HSCRP'] = u(12, 120) if kind == 'infection' else u(0.05, 2.9)
    return v


def bio(rng, sex):
    kind = rng.choice(['normal', 'liver', 'kidney', 'lipid', 'electrolyte'], p=[.35, .2, .15, .15, .15])
    u = rng.uniform
    v = {'ALT': u(8, 48), 'AST': u(14, 38), 'GGT': u(9, 55), 'ALP': u(42, 118), 'DBIL': u(1.2, 7), 'IBIL': u(3, 14),
         'ALB': u(40, 52), 'GLB': u(21, 35), 'UREA': u(3, 7.8), 'CREA': u(45, 95), 'UA': u(170, 420), 'GLU': u(4, 6.4),
         'TC': u(3.2, 5.6), 'TG': u(0.5, 1.9), 'HDL-C': u(0.9, 1.9), 'LDL-C': u(1.6, 3.6), 'K': u(3.5, 5.2),
         'NA': u(136, 146), 'CL': u(98, 109), 'CA': u(2.1, 2.55), 'P': u(0.86, 1.5), 'MG': u(0.74, 1.03),
         'CK': u(45, 290), 'LDH': u(122, 262), 'CO2': u(21, 30)}
    if kind == 'liver':
        v.update(ALT=u(80, 860), AST=u(60, 520), GGT=u(70, 380), ALP=u(110, 260), DBIL=u(9, 60), IBIL=u(12, 40), ALB=u(26, 39))
    elif kind == 'kidney':
        v.update(UREA=u(9, 31), CREA=u(130, 720), UA=u(430, 650), K=u(5.0, 6.3), P=u(1.5, 2.3))
    elif kind == 'lipid':
        v.update(TC=u(5.5, 8.4), TG=u(1.9, 6.8), GLU=u(6.3, 14.5))
        v['LDL-C'] = u(3.5, 5.8)
        v['HDL-C'] = u(0.6, 1.0)
    elif kind == 'electrolyte':
        v.update(K=u(2.4, 3.4), NA=u(122, 136), CL=u(86, 98), CO2=u(16, 22))
    v['TBIL'] = v['DBIL'] + v['IBIL']
    v['TP'] = v['ALB'] + v['GLB']
    v['A/G'] = v['ALB'] / v['GLB']
    return v


def make_rows(rng, kind, sex, codes, hct_ratio=False):
    """返回一张单子上的行：代号、数值、单位、参考范围（都还没套版式）。"""
    raw = cbc(rng, sex) if kind == 'CBC' else bio(rng, sex)
    rows = []
    for c in codes:
        ref, dec, op, x = REF[c], REF[c]['dec'], '', raw[c]
        low, high = ref[sex]
        unit = unit_of(c)
        if c == 'HCT' and hct_ratio:  # 有的医院红细胞压积印成 0.42 L/L，而不是 42%
            x, dec, unit = x / 100, 3, 'L/L'
            low, high = (rnd(float(low) / 100, 2), rnd(float(high) / 100, 2))
        value = rnd(x, dec)
        if c in ('CRP', 'HSCRP') and float(value) < 0.5:
            op, value = '<', '0.5' if c == 'CRP' else '0.50'
        rows.append({'code': c, 'op': op, 'value': value, 'unit': unit, 'low': low, 'high': high})
    return rows
