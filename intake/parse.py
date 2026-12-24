"""把识别出的文字变成数、单位、范围、日期。只认写得明白的；稍有含糊就把 sure 置成 False，交给后面标"要人看"。"""
import datetime
import re
import unicodedata
from decimal import Decimal, InvalidOperation

DASH = '-—–−~～一―‐﹣'
L = '[Ll1I|]'            # 斜杠后面的 L 常被认成 1、I
CARET = r'[\^~"\'`´*°˚“”ˆ^]'

UCUM = {'10^9/L': '10*9/L', '10^12/L': '10*12/L', 'g/L': 'g/L', '%': '%', 'L/L': 'L/L', 'fL': 'fL', 'pg': 'pg',
        'U/L': 'U/L', 'IU/L': '[IU]/L', 'μmol/L': 'umol/L', 'mmol/L': 'mmol/L', 'mg/L': 'mg/L', '': '{ratio}'}
SHOW = {'10^9/L': '×10⁹/L', '10^12/L': '×10¹²/L'}
_UNITS = [
    ('10^9/L', rf'[x×X*✕]?10{CARET}{{0,3}}9/{L}'),
    ('10^12/L', rf'[x×X*✕]?10{CARET}{{0,3}}12/{L}'),
    ('mmol/L', rf'mm[oO0][l1I|]/{L}'),
    ('μmol/L', rf'[μuUµ]m[oO0][l1I|]/{L}'),
    ('mg/L', rf'mg/{L}'),
    ('IU/L', rf'[I1l|][uU]/{L}'),
    ('U/L', rf'[uU]/{L}'),
    ('g/L', rf'g/{L}'),
    ('L/L', rf'[Ll]/{L}'),
    ('fL', r'[fF][Ll1I|]'),
    ('pg', r'[pP][gG]'),
    ('%', r'%'),
]
UNIT_RE = [(u, re.compile(p + '$')) for u, p in _UNITS]
POWER_LOST = re.compile(rf'[x×X*✕]?10[^0-9/]{{0,3}}/{L}$')   # ×10⁹/L 的小指数没认出来
UNIT_ANY = '(?:' + '|'.join(p for _, p in _UNITS) + rf'|[x×X*✕]?10[^0-9/]{{0,3}}/{L}|[A-Za-zμ]{{1,5}}/{L})'
NUM = r'\d{1,6}(?:\.\d{1,4})?'
RANGE_RE = re.compile(rf'[(\[]?({NUM})[{DASH}]{{1,4}}({NUM})[)\]]?$')
BOUND_RE = re.compile(rf'[(\[]?([<>≤≥])=?({NUM})[)\]]?$')
VALUE_RE = re.compile(rf'([<>≤≥]?)=?({NUM})$')


def clean(text):
    """全角变半角，去空格，统一几种写法。"""
    s = unicodedata.normalize('NFKC', text).replace('µ', 'μ').replace('〈', '<').replace('〉', '>')
    s = s.replace('＜', '<').replace('＞', '>').replace('⩽', '≤').replace('⩾', '≥').replace('。', '.').replace('，', ',')
    s = re.sub(r'\s+', '', s)
    if re.search('至|到|于|超过|以[上下内]', s):   # 有的单子用汉字写范围：3.5至9.5、不高于5.2、5.2以下
        s = re.sub(r'(?<=\d)[至到](?=\d)', '-', s)
        for word, sign in (('不高于', '≤'), ('不超过', '≤'), ('不低于', '≥'), ('小于', '<'), ('低于', '<'), ('大于', '>'), ('高于', '>')):
            s = re.sub(word + r'(?=\d)', sign, s)
        s = re.sub(r'(\d+(?:\.\d+)?)以[下内]', r'≤\1', s)
        s = re.sub(r'(\d+(?:\.\d+)?)以上', r'≥\1', s)
    return s


def unit(text):
    """返回 (标准单位, 是否有把握)。认不出返回 (None, False)；只差小指数返回 ('10^?/L', False)。"""
    s = clean(text)
    for u, pat in UNIT_RE:
        if pat.match(s):
            return u, True
    if s.upper() == 'LL':  # 0.42 L/L 的斜杠常常丢
        return 'L/L', True
    if POWER_LOST.match(s):
        return '10^?/L', False
    return None, False


def _digits(s):
    """数字格子里常见的认错：O 当 0，l 当 1，中点当小数点。改过就算没把握。"""
    t = s.translate(str.maketrans({'O': '0', 'o': '0', 'l': '1', 'I': '1', '|': '1', '·': '.', ',': '.', '•': '.'}))
    return t, t == s


def value(text):
    """结果。返回 (符号, 数字原文, 是否有把握) 或 None。"""
    s, sure = _digits(clean(text))
    m = VALUE_RE.match(s)
    return (m[1], m[2], sure) if m else None


def ref_range(text):
    """参考范围。返回 (下限, 上限, 是否有把握) 或 None；只有一头的，另一头是 None。"""
    s, sure = _digits(clean(text))
    m = RANGE_RE.match(s)
    if m:
        return m[1], m[2], sure and Decimal(m[1]) < Decimal(m[2])
    m = BOUND_RE.match(s)
    if m:
        return (None, m[2], sure) if m[1] in '<≤' else (m[2], None, sure)
    return None


def number(text):
    try:
        return Decimal(text)
    except (InvalidOperation, TypeError):
        return None


ARROWS = {'↑': 'H', '↓': 'L', 'H': 'H', 'L': 'L', '高': 'H', '低': 'L', '偏高': 'H', '偏低': 'L', '←': '?', '→': '?', '*': '?', '√': '?', '★': '?'}
DATE_RE = re.compile(r'(20\d\d)[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?:\D?(\d{1,2})[:：.;时](\d{2})(?:[:：.;分](\d{2}))?)?')
DATE_TIGHT = re.compile(r'(20\d\d)[-/.](\d\d)[-/.](\d\d)(\d\d)[:：.;](\d\d)')


def date(text):
    """返回 ('2026-11-04 07:34', 是否有把握) 或 None。没印时分的只返回日期。"""
    s = unicodedata.normalize('NFKC', text)
    s = re.sub(rf'[{DASH}]', '-', s)
    s = re.sub(r'\s+', ' ', s)
    s = re.sub(r'\s*([-/.年月:：])\s*', r'\1', s)
    m = DATE_TIGHT.search(s.replace(' ', '')) or DATE_RE.search(s)
    if not m:
        return None
    if m.re is DATE_RE and m[4] is None:   # 只读到日期：后面要是还跟着四个数，就是丢了冒号的时分
        t = re.match(r'\D{0,2}([01]\d|2[0-3])([0-5]\d)(?!\d)', s[m.end():])
        if t:
            return f'{int(m[1])}-{int(m[2]):02d}-{int(m[3]):02d} {t[1]}:{t[2]}', False
    g = [int(x) if x else None for x in m.groups()[:5]] + [None] * (5 - len(m.groups()[:5]))
    try:
        d = datetime.datetime(g[0], g[1], g[2], g[3] or 0, g[4] or 0)
    except ValueError:
        return None
    if g[3] is not None:
        return d.strftime('%Y-%m-%d %H:%M'), True
    return d.strftime('%Y-%m-%d'), not re.search(r'\d', s[m.end():])   # 后面还有认不成时分的数：没把握


def width(ch):
    """估一个字占多宽：汉字算 2，其他算 1，点和竖线算半个。"""
    return .5 if ch in ".,:;'|!1Il" and ch != '1' else 2 if unicodedata.east_asian_width(ch) in 'WF' else 1


def spans(text):
    """每个字的左右边界，按整段宽度归一到 0..1。"""
    w = [width(c) for c in text]
    total = sum(w) or 1
    out, x = [], 0
    for v in w:
        out.append((x / total, (x + v) / total))
        x += v
    return out
