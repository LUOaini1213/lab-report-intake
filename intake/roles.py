"""三种角色各能做什么。界面、接口、文档里的表都从这里来，只有这一份。"""

ENTRY, REVIEW, ADMIN = '录入', '复核', '管理员'
ROLES = [ENTRY, REVIEW, ADMIN]

ACTIONS = {
    'upload': ('上传检验单图片', {ENTRY}),
    'view': ('看单子（姓名、证件号、电话打码，图片上也遮住）', {ENTRY, REVIEW}),
    'reveal': ('看明文（要写原因，留记录）', {ENTRY, REVIEW}),
    'edit': ('改字段、逐项确认', {ENTRY}),
    'hand_over': ('核对完，交给复核', {ENTRY}),
    'send_back': ('有错，退回给录入', {REVIEW}),
    'submit': ('提交，写进系统', {REVIEW}),
    'summary': ('确认中英文摘要可以发出', {REVIEW}),
    'export': ('导出 FHIR 文件', {REVIEW}),
    'numbers': ('看每周数字', {REVIEW, ADMIN}),
    'audit': ('查操作记录、验证有没有被改过', {ADMIN}),
    'delete': ('按人删除', {ADMIN}),
}


def allowed(role, action):
    return role in ACTIONS[action][1]


def table():
    """给文档用的表。"""
    lines = ['| 能做什么 | ' + ' | '.join(ROLES) + ' |', '|---|' + ':-:|' * len(ROLES)]
    for name, who in ACTIONS.values():
        lines.append(f'| {name} | ' + ' | '.join('能' if r in who else '—' for r in ROLES) + ' |')
    return '\n'.join(lines)
