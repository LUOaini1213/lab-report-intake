"""给病人的中英文摘要。固定句式，不用大模型：这里错一个数都不行。只说高低，不做诊断，不出现姓名。"""
from .names import BY_CODE
from .parse import SHOW


def _range(r, lang):
    lo, hi = r['low'], r['high']
    if lo is not None and hi is not None:
        return f'{lo}–{hi}'
    if hi is not None:
        return f'不高于 {hi}' if lang == 'zh' else f'up to {hi}'
    return f'不低于 {lo}' if lang == 'zh' else f'at least {lo}'


def _list(rows, lang):
    out = []
    for r in rows:
        name = BY_CODE[r['code']]['zh' if lang == 'zh' else 'en']
        unit = SHOW.get(r['unit'], r['unit'])
        value = f"{r['op']}{r['value']}" + (f' {unit}' if unit else '')
        out.append(f'{name} {value}（单子上的范围是 {_range(r, lang)}）' if lang == 'zh' else f'{name} {value} (range on the sheet: {_range(r, lang)})')
    return ('；' if lang == 'zh' else '; ').join(out)


def write(sheet):
    rows = sheet['rows']
    high = [r for r in rows if r['level'] == 'H']
    low = [r for r in rows if r['level'] == 'L']
    none = [r for r in rows if r['level'] is None]
    inside = len(rows) - len(high) - len(low) - len(none)
    day = (sheet['dates'].get('sampled') or sheet['dates'].get('reported') or '')[:10]
    zh = [f"您带来的外院{sheet['kind']}检验单（{day} 采样）已经录入，共 {len(rows)} 项。"]
    en = [f"Your outside {'blood count' if sheet['kind'] == '血常规' else 'biochemistry'} report (sampled on {day}) has been entered: {len(rows)} results."]
    if high:
        zh.append(f'高于单子上参考范围的有 {len(high)} 项：{_list(high, "zh")}。')
        en.append(f'{len(high)} above the reference range printed on the sheet: {_list(high, "en")}.')
    if low:
        zh.append(f'低于单子上参考范围的有 {len(low)} 项：{_list(low, "zh")}。')
        en.append(f'{len(low)} below the reference range printed on the sheet: {_list(low, "en")}.')
    zh.append(f'其余 {inside} 项在范围内。' if high or low else f'{inside} 项都在单子上印的参考范围内。')
    en.append(f"The {'other ' if high or low else ''}{inside} results are within the printed range.")
    if none:
        zh.append(f'另有 {len(none)} 项单子上没印参考范围，没有比较。')
        en.append(f'{len(none)} results have no printed range and were not compared.')
    zh.append('这里只是把数字和单子上印的范围作比较，不是诊断，请以医生的意见为准。')
    en.append('This only compares the numbers with the range printed on the sheet. It is not a diagnosis; please follow your doctor\'s advice.')
    return ''.join(zh), ' '.join(en)
