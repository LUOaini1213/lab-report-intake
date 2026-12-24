"""从证据到表格：找表头、分左右栏、把每段文字放进该在的列，拼成一行一行的结果。

不靠固定位置。表头给出每一列大概在哪，再用每一列里实际的内容（数、单位、范围）把边界量准。
"""
import re
from statistics import median

from . import names, parse

HEAD = [('ref', ['参考', '范围', '区间', '正常值', '标准值', 'Reference', 'Range']),
        ('unit', ['单位', 'Unit']),
        ('result', ['结果', '测定值', '检测值', '检验值', '测试值', '测量值', '实测', '数值', 'Result', 'Value']),
        ('flag', ['提示', '标志', '标识', '标记', '状态', '高低', '异常', 'Flag']),
        ('abbr', ['缩写', '代号', '英文', '简称', '代码', '编码', 'Code', 'Abbr']),
        ('seq', ['序号', '编号', '行号', 'No.']),
        ('name', ['项目', '名称', '内容', '指标', 'Item', 'Test'])]
WEAK = [('ref', '参'), ('unit', '位'), ('result', '果'), ('name', '目')]   # 表头词认错一个字时，凭剩下的字认；只在同一行还有别的清楚表头时才算
FOOT = re.compile(r'检验者|检验员|检验人|检验[:：]|检验医师|审核|复核|报告时间|报告日期|报告[:：]|采样|采集|接收|备注|注[:：]|声明|负责|打印|仅供|合成样张|医师|医生|签名|签字|说明')
LATIN_BEFORE = re.compile(r'[A-Za-zΑ-ω]$')


class Piece:
    """一小块文字，知道自己是什么（数、单位、范围……）、在哪、把握多大。"""

    def __init__(self, kind, text, token, a=0.0, b=1.0, whole=True):
        self.kind, self.text, self.token, self.whole = kind, text, token, whole
        q = token['box']
        lerp = lambda p, r, t: [p[0] + (r[0] - p[0]) * t, p[1] + (r[1] - p[1]) * t]
        self.box = [lerp(q[0], q[1], a), lerp(q[0], q[1], b), lerp(q[3], q[2], b), lerp(q[3], q[2], a)]
        xs, ys = [p[0] for p in self.box], [p[1] for p in self.box]
        self.x0, self.x1, self.y0, self.y1 = min(xs), max(xs), min(ys), max(ys)
        self.cx, self.cy, self.h = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2, self.y1 - self.y0

    def __repr__(self):
        return f'{self.kind}:{self.text}'


def kind_of(s):
    """整段就是一样东西的话，是什么。"""
    if parse.unit(s)[0]:
        return 'unit'
    r = parse.ref_range(s)
    if r and r[0] is not None and r[1] is not None:
        return 'range'
    if r:
        return 'bound'
    if parse.value(s):
        return 'number'
    if s in parse.ARROWS:
        return 'arrow'
    return None


PEEL = [('range', re.compile(rf'[(\[]?{parse.NUM}[{parse.DASH}]{{1,4}}{parse.NUM}[)\]]?$')),
        ('bound', re.compile(rf'[(\[]?[<>≤≥]=?{parse.NUM}[)\]]?$')),
        ('unit', re.compile(parse.UNIT_ANY + '$')),
        ('arrow', re.compile(r'(?:[↑↓←→*]|(?<=\d)[HL]|偏高|偏低)$')),
        ('number', re.compile(rf'{parse.NUM}$'))]


def split(token):
    """一段识别文字拆成几块。多数本来就是一块；挨得近的列会被认成一段，这里拆开。"""
    s = parse.clean(token['text'])
    if not s:
        return []
    kind = kind_of(s)
    if kind:
        return [Piece(kind, s, token)]
    if s[0] in '↑↓←→*√' and kind_of(s[1:]) in ('number', 'bound'):
        cut = parse.spans(s)[0][1]
        return [Piece('arrow', s[0], token, 0, cut, False), Piece(kind_of(s[1:]), s[1:], token, cut, 1, False)]
    sp = parse.spans(s)
    out = []
    m = re.match(r'(\d{1,2})[.、]?(?=[一-鿿γβα*]|[A-Za-z]{2})', s)   # "12红细胞"是序号；"48L"是偏低的 48
    start = m.end() if m and not parse.unit(s[m.end():])[0] else 0
    if start:
        out.append(Piece('seq', m[1], token, 0, sp[start - 1][1], False))
    n = names.starts_with_name(s[start:])
    after = s[start + n:]
    if n and (not after or re.match(r'[(\[]?[\d<>≤≥↑↓←→*]', after)):  # 名字后面紧跟着数才拆；"白蛋白/肌酐比值"不能拆出一个白蛋白
        out.append(Piece('text', s[start:start + n], token, sp[start][0], sp[start + n - 1][1], start == 0 and n == len(s)))
        start += n
    end, tail = len(s), []
    while end > start:
        rest = s[start:end]
        for kind, pat in PEEL:
            m = pat.search(rest)
            # "CO2"里的 2 不是结果，前面紧挨着英文字母的数和单位不拆；"3.21L10^12/L"这种以数字开头的单位除外
            glued = m and kind in ('number', 'unit') and LATIN_BEFORE.search(rest[:m.start()]) and not (kind == 'unit' and not m[0][0].isalpha())
            if m and not glued:
                a = start + m.start()
                tail.append(Piece(kind, s[a:end], token, sp[a][0], sp[end - 1][1], False))
                end = a
                break
        else:
            break
    if end > start:
        out.append(Piece('text', s[start:end], token, sp[start][0], sp[end - 1][1], start == 0 and end == len(s)))
    return out + tail[::-1]


def to_lines(pieces, tol=.55):
    """按高度归成一行一行。"""
    lines = []
    for p in sorted(pieces, key=lambda p: p.cy):
        if lines and abs(p.cy - lines[-1][0]) < tol * max(8, median(q.h for q in lines[-1][1])):
            lines[-1][1].append(p)
            lines[-1][0] = median(q.cy for q in lines[-1][1])
        else:
            lines.append([p.cy, [p]])
    return [sorted(ps, key=lambda p: p.x0) for _, ps in lines]


def header_pieces(token):
    """表头的一段文字对应哪几列（"结果单位参考范围"连在一起时会拆成三列）。"""
    s = parse.clean(token['text'])
    if len(s) > 24 or '：' in token['text'] or ':' in s:
        return []
    hits = []
    for role, words in HEAD:
        for w in words:
            i = s.lower().find(w.lower())
            if i >= 0 and not any(i < b and a < i + len(w) for _, a, b in hits):
                hits.append((role, i, i + len(w)))
    if not hits:
        weak = next((role for role, ch in WEAK if len(s) <= 5 and ch in s), None)
        if weak:
            p = Piece('head', s, token)
            p.role, p.weak = weak, True
            return [p]
        return []
    hits.sort(key=lambda h: h[1])
    merged = [list(hits[0])]
    for role, a, b in hits[1:]:
        # "参考范围""项目名称"是一列；"英文名称"按前面的词算
        if role == merged[-1][0] or a - merged[-1][2] <= 0 and role == 'name':
            merged[-1][2] = b
        else:
            merged.append([role, a, b])
    sp = parse.spans(s)
    edges = [0] + [m[1] for m in merged[1:]] + [len(s)]
    out = []
    for (role, _, _), a, b in zip(merged, edges, edges[1:]):
        p = Piece('head', s[a:b], token, sp[a][0], sp[b - 1][1], len(merged) == 1)
        p.role, p.weak = role, False
        out.append(p)
    return out


def find_header(tokens):
    """返回 (表头各列, 表头底边高度, 项目名是不是在上一行)。找不到返回 (None, ...)。"""
    lines = to_lines([p for t in tokens for p in header_pieces(t)])
    for i, line in enumerate(lines):
        if len({p.role for p in line if not p.weak}) < 2:
            continue
        roles = {p.role for p in line}
        if len(roles) >= 3 or 'result' in roles and len(roles) >= 2:
            above = 'name' not in roles and 'abbr' not in roles
            if above and i and any(p.role == 'name' for p in lines[i - 1]) and line[0].cy - lines[i - 1][0].cy < 3 * line[0].h:
                line = [p for p in lines[i - 1] if p.role == 'name'][:1] + line
            return line, max(p.y1 for p in line), above
    return None, None, False


def gutter(lo, hi, pieces, tolerance=0):
    """在 lo 到 hi 之间找一条竖缝：压着的字最少，其次最宽。返回缝的中线。tolerance：允许有几块零星的字压着。"""
    lo, hi = int(lo), int(hi)
    if hi - lo < 3:
        return (lo + hi) / 2
    count = [0] * (hi - lo + 1)
    for p in pieces:
        a, b = max(lo, int(p.x0)), min(hi, int(p.x1))
        for x in range(a, b + 1):
            count[x - lo] += 1
    limit = min(count) + tolerance
    best, at, run = 0, (lo + hi) / 2, 0
    for i, c in enumerate(count + [limit + 1]):
        if c <= limit:
            run += 1
        else:
            if run > best:
                best, at = run, lo + i - run / 2
            run = 0
    return at


def split_blocks(head, pieces):
    """左右双栏：表头里同一列出现第二次，就是右边那一栏的开始。返回 [(该栏表头, 左边界, 右边界)]。"""
    groups = [[]]
    for p in sorted(head, key=lambda p: p.x0):
        if any(q.role == p.role for q in groups[-1]):
            groups.append([])
        groups[-1].append(p)
    groups = [g for g in groups if any(p.role == 'result' for p in g)] or [g for g in groups if len(g) >= 3] or groups[:1]
    edges = [float('-inf')] + [gutter(a[-1].cx, b[0].cx, pieces) for a, b in zip(groups, groups[1:])] + [float('inf')]
    return [(g, edges[i], edges[i + 1]) for i, g in enumerate(groups)]


EXPECT = {'result': ('number',), 'unit': ('unit',), 'ref': ('range', 'bound'), 'flag': ('arrow',), 'seq': ('seq', 'number'), 'name': ('text',), 'abbr': ('text',)}


def column_edges(head, lines):
    """每一列的左右边界：先按表头猜每列在哪，再看列里真正的内容，在相邻两列之间找竖缝。"""
    cols = {}
    for p in head:
        cols.setdefault(p.role, [p.x0, p.x1])
    everything = [p for line in lines for p in line]
    # 表头里这一列没认出来，但内容整列都在：按内容补上
    known = lambda p: p.kind == 'text' and names.look_up(p.text)[0]
    for role, own in (('ref', [p for p in everything if p.kind == 'range']), ('unit', [p for p in everything if p.kind == 'unit']),
                      ('name', [p for p in everything if known(p)] if 'abbr' not in cols else [])):
        if role not in cols and len(own) >= max(3, len(lines) // 2):
            cols[role] = [median(p.x0 for p in own), median(p.x1 for p in own)]
    if 'result' not in cols:   # 剩下的数，离序号列最远、最整齐的那一列就是结果
        far = [p for p in everything if p.kind == 'number' and not ('seq' in cols and p.x1 < cols['seq'][1] + p.h)]
        if len(far) >= 3:
            cols['result'] = [median(p.x0 for p in far), median(p.x1 for p in far)]
    got = {r: [] for r in cols}
    for p in everything:
        role = min(cols, key=lambda r: max(cols[r][0] - p.x1, p.x0 - cols[r][1], 0) + abs(p.cx - sum(cols[r]) / 2) * .01)
        if p.kind in EXPECT[role]:   # 只有内容和表头说的一致，才拿来量边界；别列里拆出来的碎数字不能把结果列带跑
            got[role].append(p)
    # 靠左对齐的列，左边界最稳；用"多数内容的左边"和"多数内容的中间"当搜索范围
    left = {r: median(p.x0 for p in got[r]) if len(got[r]) >= 3 else cols[r][0] for r in cols}
    mid = {r: median(p.cx for p in got[r]) if len(got[r]) >= 3 else sum(cols[r]) / 2 for r in cols}
    order = sorted(cols, key=lambda r: mid[r])
    few = len(lines) // 8
    edges = [float('-inf')]
    for a, b in zip(order, order[1:]):
        edges.append(gutter(min(mid[a], left[b]), max(mid[a], left[b] + 2), everything, few))
    edges.append(float('inf'))
    return [(r, edges[i], edges[i + 1]) for i, r in enumerate(order)]


def cells(line, edges):
    """一行里每一块归到哪一列。"""
    out = {r: [] for r, _, _ in edges}
    for p in line:
        for r, a, b in edges:
            if a <= p.cx < b:
                out[r].append(p)
                break
    return out


def cells_without_header(line):
    """表头没认出来：只能看内容猜。范围、单位一眼能认；剩下的数当结果。"""
    out = {r: [] for r in ('seq', 'name', 'result', 'flag', 'unit', 'ref')}
    for p in line:
        role = {'range': 'ref', 'unit': 'unit', 'arrow': 'flag', 'text': 'name', 'number': 'result', 'bound': 'ref', 'seq': 'seq'}[p.kind]
        out[role].append(p)
    if out['name'] and len(out['result']) > 1 and out['result'][0].x1 < out['name'][0].x0:
        out['seq'].append(out['result'].pop(0))
    return out


def table_rows(tokens):
    """返回 (行列表, 表头是否找到, 漏行提醒列表)。每行是 {列名: [Piece...]}，外加 'y' 和 'block'。"""
    head, bottom, name_above = find_header(tokens)
    if head is None:
        body = [p for t in tokens if not FOOT.search(parse.clean(t['text'])) for p in split(t)]
        rows, left = [], []
        for line in to_lines(body):
            c, y = cells_without_header(line), median(p.cy for p in line)
            if c['name'] and c['result'] and (c['ref'] or c['unit']):
                rows.append({**c, 'y': y, 'block': 0})
            elif len(line) >= 3 or c['result'] and len(line) >= 2:
                left.append({'block': 0, 'y': y, 'after': len(rows) - 1})
        top = rows[0]['y'] if rows else float('inf')
        return rows, False, [g for g in left if g['y'] > top or not rows]
    head_ids = {id(p.token) for p in head}
    below = [t for t in tokens if id(t) not in head_ids and min(p[1] for p in t['box']) > bottom - .4 * head[0].h]
    # 表格到哪里结束：最后一行"像数据"的下面。页脚的字（检验者、备注……）本身不算数据，也不能把表格提前截断
    footer = lambda t: FOOT.search(parse.clean(t['text'])) and not names.starts_with_name(t['text'])
    pieces = [p for t in below if not footer(t) for p in split(t)]
    data = [ln for ln in to_lines(pieces) if len({p.kind for p in ln if p.kind in ('number', 'unit', 'range', 'bound')}) >= 2]
    end = median(p.cy for p in data[-1]) if data else float('inf')
    feet = [median(p[1] for p in t['box']) for t in below if footer(t)]
    foot = min([y for y in feet if y > end] or [float('inf')])
    body = [p for p in pieces if p.cy < foot - .2 * p.h]
    if name_above:   # 表头里没看到项目名那一列：是名字单独占一行，还是只是表头的词没见过？看内容
        named = [ln for ln in to_lines(body) if any(p.kind == 'text' and names.look_up(p.text)[0] for p in ln)]
        name_above = sum(any(p.kind in ('number', 'range') for p in ln) for ln in named) * 2 < max(1, len(named))
    rows, gaps = [], []
    for b, (cols, x0, x1) in enumerate(split_blocks(head, body)):
        mine = [p for p in body if x0 <= p.cx < x1]
        if not mine:
            continue
        lines = to_lines(mine)
        value_lines = [ln for ln in lines if any(p.kind != 'text' for p in ln)] if name_above else lines
        edges = column_edges([p for p in cols if not (name_above and p.role == 'name')], value_lines)
        block, waiting = [], None
        for line in lines:
            if name_above:
                solid = [p for p in line if p.kind in ('number', 'range', 'bound', 'unit') and p.whole]
                if not solid:  # 这一行是项目名，等下一行的结果
                    if waiting:
                        block.append(waiting)
                    waiting = {**{r: [] for r, _, _ in edges}, 'name': line, 'y': median(p.cy for p in line), 'block': b}
                    continue
                c = cells(line, edges)
                if waiting:
                    block.append({**waiting, **c, 'name': waiting['name'], 'y2': median(p.cy for p in line)})
                    waiting = None
                else:
                    block.append({**c, 'name': [], 'y': median(p.cy for p in line), 'block': b})
            else:
                c = cells(line, edges)
                c.setdefault('name', [])
                block.append({**c, 'y': median(p.cy for p in line), 'block': b})
        if waiting:
            block.append(waiting)
        kept = [r for r in block if worth_keeping(r)]
        gaps += missing_lines(kept, bottom, b)
        # 表格里拼不成一行、又带着数或好几块字的：也提醒，不悄悄丢掉
        for r in block:
            ps = [p for v in r.values() if isinstance(v, list) for p in v]
            if r not in kept and (len(ps) >= 2 or any(p.kind in ('number', 'range', 'bound') for p in ps)):
                gaps.append({'block': b, 'y': r['y'], 'after': -1})
        rows += kept
    return rows, True, gaps


def worth_keeping(r):
    """像一行检验项目：有名字，或者至少有两样数据。零星的噪点丢掉。"""
    text = ''.join(p.text for p in r.get('name', []) + r.get('abbr', []))
    data = sum(bool([p for p in r.get(c, []) if p.kind in EXPECT[c]]) for c in ('result', 'unit', 'ref'))
    return data >= 2 or data >= 1 and len(text) >= 1 or bool(names.look_up(text)[0]) or len(text) >= 3 and data >= 1


def missing_lines(block, head_bottom, b):
    """行距忽然变成两倍，中间多半漏了一行。"""
    ys = [r['y'] for r in block]
    if len(ys) < 4:
        return []
    steps = [q - p for p, q in zip(ys, ys[1:])]
    pitch = median(steps)
    out = [{'block': b, 'y': (p + q) / 2, 'after': i} for i, (p, q) in enumerate(zip(ys, ys[1:])) if q - p > 1.6 * pitch]
    if ys[0] - head_bottom > 1.75 * pitch:
        out.insert(0, {'block': b, 'y': ys[0] - pitch, 'after': -1})
    return out
