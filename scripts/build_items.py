"""把项目词表写成 intake/items.json。

每行：代号, 中文名, 英文名, LOINC, 别名, 缩写, {单位: [可能的最小值, 可能的最大值]}

- LOINC 编码逐条在公开术语服务器上查过（scripts/check_loinc.py，结果在 intake/loinc.json）。
- "可能的范围"是假设：故意放得很宽，只用来拦明显读错的数（比如丢了小数点），
  不是参考范围，也不是危急值。上线前要由检验科给出自己的数。
"""
import json
import pathlib

G9, G12 = '10^9/L', '10^12/L'
PCT = {'%': [0, 100]}


def diff(zh, code, en, loinc_pct, loinc_abs, abbrs, hi_abs):
    """五种白细胞：百分比和绝对值各一条。"""
    names = [zh] + ([zh.replace('性粒细胞', w) for w in ('粒细胞', '细胞', '性粒')] if zh.startswith('嗜') else [])
    if zh == '中性粒细胞':
        names.append('嗜中性粒细胞')
    p_words = ['百分比', '百分率', '百分数', '比率', '比例', '%', '百分含量', '相对值']
    a_words = ['绝对值', '计数', '数', '#', '绝对计数', '绝对数', '数目']
    return [
        [f'{code}%', f'{zh}百分比', f'{en} percentage', loinc_pct,
         [n + w for n in names for w in p_words], [a + '%' for a in abbrs], PCT],
        [f'{code}#', f'{zh}绝对值', f'{en} count', loinc_abs,
         [n + w for n in names for w in a_words], [a + '#' for a in abbrs], {G9: [0, hi_abs]}],
    ]


ROWS = [
    # 血常规
    ['WBC', '白细胞计数', 'White blood cell count', '6690-2',
     ['白细胞', '白细胞数', '白细胞总数', '白细胞数目', '白血球', '白血球计数', '白血球数'], ['WBC'], {G9: [0.05, 400]}],
    ['RBC', '红细胞计数', 'Red blood cell count', '789-8',
     ['红细胞', '红细胞数', '红细胞总数', '红细胞数目', '红血球', '红血球计数', '红血球数'], ['RBC'], {G12: [0.5, 10]}],
    ['HGB', '血红蛋白', 'Hemoglobin', '718-7',
     ['血红蛋白浓度', '血红蛋白量', '血红蛋白测定', '血色素'], ['HGB', 'Hb'], {'g/L': [15, 260]}],
    ['HCT', '红细胞压积', 'Hematocrit', '4544-3',
     ['红细胞比容', '血细胞比容', '红细胞比积', '血细胞压积', '血细胞比积'], ['HCT'], {'%': [5, 80], 'L/L': [0.05, 0.8]}],
    ['MCV', '平均红细胞体积', 'Mean corpuscular volume', '787-2',
     ['红细胞平均体积'], ['MCV'], {'fL': [40, 160]}],
    ['MCH', '平均红细胞血红蛋白含量', 'Mean corpuscular hemoglobin', '785-6',
     ['平均血红蛋白含量', '平均血红蛋白量', '红细胞平均血红蛋白含量', '红细胞平均血红蛋白量', '平均红细胞血红蛋白量'], ['MCH'], {'pg': [8, 60]}],
    ['MCHC', '平均红细胞血红蛋白浓度', 'Mean corpuscular hemoglobin concentration', '786-4',
     ['平均血红蛋白浓度', '红细胞平均血红蛋白浓度'], ['MCHC'], {'g/L': [150, 500]}],
    ['RDW-CV', '红细胞分布宽度变异系数', 'Red cell distribution width (CV)', '115741-1',
     ['红细胞分布宽度CV', '红细胞体积分布宽度变异系数', '红细胞分布宽度变异系数CV'], ['RDW-CV', 'RDWCV'], {'%': [5, 50]}],
    ['RDW-SD', '红细胞分布宽度标准差', 'Red cell distribution width (SD)', '115742-9',
     ['红细胞分布宽度SD', '红细胞体积分布宽度标准差'], ['RDW-SD', 'RDWSD'], {'fL': [15, 160]}],
    ['PLT', '血小板计数', 'Platelet count', '777-3',
     ['血小板', '血小板数', '血小板总数', '血小板数目'], ['PLT'], {G9: [1, 3000]}],
    ['MPV', '平均血小板体积', 'Mean platelet volume', '32623-1',
     ['血小板平均体积'], ['MPV'], {'fL': [4, 20]}],
    ['PDW', '血小板分布宽度', 'Platelet distribution width', '32207-3',
     ['血小板体积分布宽度'], ['PDW'], {'fL': [4, 30]}],
    ['PCT', '血小板压积', 'Plateletcrit', '51637-7',
     ['血小板比容', '血小板比积'], ['PCT'], {'%': [0.01, 2]}],
    ['P-LCR', '大型血小板比率', 'Large platelet ratio', '48386-7',
     ['大血小板比率', '大血小板比例', '大型血小板比例', '大血小板百分比', '大型血小板', '大型血小板百分比'], ['P-LCR', 'PLCR'], {'%': [1, 80]}],
    *diff('中性粒细胞', 'NEUT', 'Neutrophil', '770-8', '751-8', ['NEUT', 'NE', 'NEU', 'GRAN'], 380),
    *diff('淋巴细胞', 'LYMPH', 'Lymphocyte', '736-9', '731-0', ['LYMPH', 'LYM', 'LY'], 380),
    *diff('单核细胞', 'MONO', 'Monocyte', '5905-5', '742-7', ['MONO', 'MON', 'MO'], 100),
    *diff('嗜酸性粒细胞', 'EO', 'Eosinophil', '713-8', '711-2', ['EO', 'EOS'], 100),
    *diff('嗜碱性粒细胞', 'BASO', 'Basophil', '706-2', '704-7', ['BASO', 'BAS', 'BA'], 50),
    ['CRP', 'C反应蛋白', 'C-reactive protein', '1988-5',
     ['C-反应蛋白', '全程C反应蛋白'], ['CRP'], {'mg/L': [0, 700]}],
    ['HSCRP', '超敏C反应蛋白', 'High-sensitivity C-reactive protein', '30522-7',
     ['超敏C-反应蛋白', '高敏C反应蛋白'], ['hs-CRP', 'hsCRP'], {'mg/L': [0, 700]}],
    # 生化
    ['ALT', '丙氨酸氨基转移酶', 'Alanine aminotransferase', '1742-6',
     ['谷丙转氨酶', '丙氨酸转氨酶', '丙氨酸氨基转换酶', '血清丙氨酸氨基转移酶'], ['ALT', 'GPT'], {'U/L': [0, 30000], 'IU/L': [0, 30000]}],
    ['AST', '天门冬氨酸氨基转移酶', 'Aspartate aminotransferase', '1920-8',
     ['天冬氨酸氨基转移酶', '门冬氨酸氨基转移酶', '谷草转氨酶', '天冬氨酸转氨酶', '血清天门冬氨酸氨基转移酶'], ['AST', 'GOT'],
     {'U/L': [0, 30000], 'IU/L': [0, 30000]}],
    ['GGT', 'γ-谷氨酰转移酶', 'Gamma-glutamyl transferase', '2324-2',
     ['谷氨酰转移酶', '谷氨酰转肽酶', 'γ-谷氨酰转肽酶', 'γ-谷氨酰基转移酶', '谷氨酰基转移酶'], ['GGT', 'γ-GT', 'GT'],
     {'U/L': [0, 10000], 'IU/L': [0, 10000]}],
    ['ALP', '碱性磷酸酶', 'Alkaline phosphatase', '6768-6', ['血清碱性磷酸酶'], ['ALP', 'AKP'],
     {'U/L': [1, 10000], 'IU/L': [1, 10000]}],
    ['TBIL', '总胆红素', 'Total bilirubin', '14631-6', ['血清总胆红素'], ['TBIL', 'T-BIL'], {'μmol/L': [0, 1200]}],
    ['DBIL', '直接胆红素', 'Direct bilirubin', '14629-0', ['结合胆红素', '血清直接胆红素'], ['DBIL', 'D-BIL'], {'μmol/L': [0, 900]}],
    ['IBIL', '间接胆红素', 'Indirect bilirubin', '14630-8', ['非结合胆红素', '未结合胆红素'], ['IBIL', 'I-BIL'], {'μmol/L': [0, 900]}],
    ['TP', '总蛋白', 'Total protein', '2885-2', ['血清总蛋白'], ['TP'], {'g/L': [15, 200]}],
    ['ALB', '白蛋白', 'Albumin', '1751-7', ['血清白蛋白'], ['ALB'], {'g/L': [5, 80]}],
    ['GLB', '球蛋白', 'Globulin', '10834-0', ['血清球蛋白'], ['GLB', 'GLO', 'GLOB'], {'g/L': [3, 120]}],
    ['A/G', '白球比', 'Albumin/globulin ratio', '1759-0',
     ['白球比例', '白球比值', '白蛋白/球蛋白', '白/球比值', '白/球', '白球蛋白比值', '白蛋白球蛋白比值', '白/球比', '白/球比例'], ['A/G'], {'': [0.05, 8]}],
    ['UREA', '尿素', 'Urea', '22664-7', ['血清尿素', '血尿素'], ['UREA', 'Ur'], {'mmol/L': [0.2, 120]}],
    ['BUN', '尿素氮', 'Urea nitrogen', '14937-7', ['血尿素氮', '血清尿素氮'], ['BUN'], {'mmol/L': [0.2, 120]}],
    ['CREA', '肌酐', 'Creatinine', '14682-9', ['血肌酐', '血清肌酐', '肌酐测定'], ['CREA', 'Cr', 'CRE', 'SCr'], {'μmol/L': [5, 3500]}],
    ['UA', '尿酸', 'Uric acid', '14933-6', ['血尿酸', '血清尿酸'], ['UA', 'URIC'], {'μmol/L': [5, 3000]}],
    ['GLU', '葡萄糖', 'Glucose', '14749-6', ['血糖', '血清葡萄糖', '葡萄糖测定'], ['GLU'], {'mmol/L': [0.2, 120]}],
    ['FPG', '空腹血糖', 'Fasting glucose', '14771-0', ['空腹葡萄糖', '空腹血葡萄糖'], ['FPG', 'FBG'], {'mmol/L': [0.2, 120]}],
    ['TC', '总胆固醇', 'Total cholesterol', '14647-2', ['胆固醇', '血清总胆固醇'], ['TC', 'CHOL', 'TCHO', 'T-CHO'], {'mmol/L': [0.3, 50]}],
    ['TG', '甘油三酯', 'Triglycerides', '14927-8', ['三酰甘油', '甘油三脂', '血清甘油三酯'], ['TG'], {'mmol/L': [0.05, 150]}],
    ['HDL-C', '高密度脂蛋白胆固醇', 'HDL cholesterol', '14646-4',
     ['高密度脂蛋白', '高密度脂蛋白-胆固醇', '高密度胆固醇', '高密度脂蛋白-C'], ['HDL-C', 'HDL'], {'mmol/L': [0.02, 8]}],
    ['LDL-C', '低密度脂蛋白胆固醇', 'LDL cholesterol', '22748-8',
     ['低密度脂蛋白', '低密度脂蛋白-胆固醇', '低密度胆固醇', '低密度脂蛋白-C'], ['LDL-C', 'LDL'], {'mmol/L': [0.05, 40]}],
    ['K', '钾', 'Potassium', '2823-3', ['血清钾', '血钾', '钾离子'], ['K', 'K+'], {'mmol/L': [0.8, 14]}],
    ['NA', '钠', 'Sodium', '2951-2', ['血清钠', '血钠', '钠离子'], ['Na', 'Na+'], {'mmol/L': [80, 220]}],
    ['CL', '氯', 'Chloride', '2075-0', ['血清氯', '血氯', '氯离子', '氯化物'], ['Cl', 'Cl-'], {'mmol/L': [40, 180]}],
    ['CA', '钙', 'Calcium', '2000-8', ['总钙', '血清钙', '血钙', '血清总钙'], ['Ca', 'Ca2+'], {'mmol/L': [0.4, 6]}],
    ['P', '磷', 'Phosphate', '14879-1', ['无机磷', '血清磷', '血磷', '血清无机磷'], ['P', 'PHOS', 'IP'], {'mmol/L': [0.05, 8]}],
    ['MG', '镁', 'Magnesium', '2601-3', ['血清镁', '血镁', '镁离子'], ['Mg', 'Mg2+'], {'mmol/L': [0.1, 8]}],
    ['CK', '肌酸激酶', 'Creatine kinase', '2157-6', ['磷酸肌酸激酶', '血清肌酸激酶'], ['CK', 'CPK'],
     {'U/L': [1, 500000], 'IU/L': [1, 500000]}],
    ['LDH', '乳酸脱氢酶', 'Lactate dehydrogenase', '2532-0', ['血清乳酸脱氢酶'], ['LDH', 'LD'],
     {'U/L': [10, 100000], 'IU/L': [10, 100000]}],
    ['CO2', '二氧化碳结合力', 'Total carbon dioxide', '2028-9',
     ['总二氧化碳', '二氧化碳总量', '二氧化碳', '二氧化碳含量'], ['CO2', 'CO2CP', 'TCO2', 'CO2-CP'], {'mmol/L': [1, 70]}],
]

# 照片一糊，小数点最先丢。下面这些项目在单子上几乎总带小数（按常见单子归纳，假设），读成整数就要人看：
# 参考范围带小数的，和只有结果带小数的
RANGE_HAS_POINT = {'WBC', 'RBC', 'NEUT#', 'LYMPH#', 'MONO#', 'EO#', 'BASO#', 'PCT', 'A/G', 'UREA', 'BUN', 'GLU', 'FPG', 'TC', 'TG', 'HDL-C', 'LDL-C', 'K', 'CA', 'P', 'MG'}
RESULT_HAS_POINT = RANGE_HAS_POINT | {'HCT', 'MPV', 'PDW', 'RDW-CV', 'TBIL', 'DBIL', 'IBIL', 'CRP', 'HSCRP', 'NEUT%', 'LYMPH%', 'MONO%', 'EO%', 'BASO%'}



def usual_ranges():
    """每个项目在单子上常见的参考范围，男女合起来取最宽。只用来发现"范围读错了好几倍"（多半是小数点丢了），
    不用来判断高低：高低只和单子上印的比。来源同 synth/ref_ranges.json。"""
    ref = json.loads((pathlib.Path(__file__).resolve().parents[1] / 'synth/ref_ranges.json').read_text(encoding='utf-8'))['items']
    out = {}
    for code, r in ref.items():
        lows, highs = [r[s][0] for s in 'MF'], [r[s][1] for s in 'MF']
        out[code] = [min(map(float, lows)) if all(lows) else None, max(map(float, highs)) if all(highs) else None]
    out['BUN'], out['FPG'] = out['UREA'], out['GLU']
    return out


if __name__ == '__main__':
    items, usual = [], usual_ranges()
    for code, zh, en, loinc, aliases, abbrs, units in ROWS:
        items.append({'code': code, 'zh': zh, 'en': en, 'loinc': loinc,
                      'aliases': list(dict.fromkeys([zh] + aliases)), 'abbrs': abbrs, 'units': units,
                      'point': 'both' if code in RANGE_HAS_POINT else 'result' if code in RESULT_HAS_POINT else '', 'usual': usual[code]})
    seen = {}
    for it in items:
        for a in it['aliases'] + it['abbrs']:
            k = a.upper()
            assert seen.setdefault(k, it['code']) == it['code'], f'同一个叫法指向两个项目：{a}'
    out = pathlib.Path(__file__).resolve().parents[1] / 'intake' / 'items.json'
    lines = ',\n '.join(json.dumps(i, ensure_ascii=False) for i in items)
    out.write_text('[' + lines + ']\n', encoding='utf-8', newline='\n')
    print(len(items), '个项目写进', out.name)
