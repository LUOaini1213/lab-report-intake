'use strict';
// 演示网页用的"假接口"：数据是真程序跑出来录好的，存在 DEMO 里。改和确认在网页内存里进行，刷新就复原。
(() => {
  const copy = x => JSON.parse(JSON.stringify(x));
  const sheets = copy(DEMO.sheets), log = [], state = {};
  const USERS = { entry: { name: '录入员甲', role: '录入' }, review: { name: '复核员乙', role: '复核' }, admin: { name: '管理员丙', role: '管理员' } };
  let me = null;
  const no = text => { throw new Error(text); };
  const note = (action, target = '', detail = '') => log.unshift({ seq: log.length + 1, at: new Date(Date.now() + 288e5).toISOString().slice(0, 19), actor: me?.name || '程序', role: me?.role || '-', action, target, detail });
  const get = id => sheets.find(s => s.id === id) || no('没有这张单子');
  const openOf = s => [...s.rows.flatMap(r => ['item', 'result', 'unit', 'ref'].filter(k => r.fields[k].why.length && !r.fields[k].seen).map(k => [r.id, k])),
    ...Object.keys(s.dates).filter(k => s.dates[k].why.length && !s.dates[k].seen).map(k => ['date', k]), ...s.gaps.map((g, i) => g.seen ? null : ['gap', i]).filter(Boolean)];
  const level = r => {
    const v = parseFloat(r.fields.result.value), { low, high } = r.fields.ref;
    r.level = isNaN(v) || (low == null && high == null) ? null : low != null && v < parseFloat(low) ? 'L' : high != null && v > parseFloat(high) ? 'H' : 'N';
  };
  const show = s => { s.open = openOf(s); return copy(s); };
  const NUM = /^([<>≤≥]?)(\d{1,6}(?:\.\d{1,4})?)$/;

  function edit(s, b) {
    const text = String(b.value ?? '').trim();
    if (b.field === 'hospital') { text.length > 2 || no('请写出单子上的医院名'); s.hospital = text; return; }
    if (b.row === 'patient') no('演示网页里不改病人信息，真应用可以');
    if (b.row === 'date') { /^\d{4}-\d\d-\d\d( \d\d:\d\d)?$/.test(text) || no('日期请写成 2026-11-04 07:34 这样'); Object.assign(s.dates[b.field], { value: text, why: [], seen: me.name, edited: true }); return; }
    const r = s.rows.find(x => x.id === b.row), f = r.fields[b.field];
    if (b.field === 'result') { const m = text.match(NUM) || no('结果要写成数字，比如 5.23 或 <0.5'); f.op = m[1]; f.value = m[2]; }
    else if (b.field === 'ref') {
      const m = text.match(/^(\d+(?:\.\d+)?)\s*[-–—~～]+\s*(\d+(?:\.\d+)?)$/), n = text.match(/^([<>≤≥])\s*(\d+(?:\.\d+)?)$/);
      if (m) Object.assign(f, { low: m[1], high: m[2], value: text }); else if (n) Object.assign(f, '<≤'.includes(n[1]) ? { low: null, high: n[2], value: text } : { low: n[2], high: null, value: text }); else no('参考范围要写成 3.5-9.5 或 <5.2 这样');
    } else if (b.field === 'unit') f.value = text === '（无）' ? '' : text;
    else { text || no('请从列表里选一个项目'); f.value = r.code = text; }
    Object.assign(f, { text, why: f.why.length ? f.why : ['human'], seen: me.name, edited: true });
    level(r); note('改字段', s.id, `第 ${b.row.slice(1)} 行的${{ item: '项目', result: '结果', unit: '单位', ref: '参考范围' }[b.field]}`);
  }

  const routes = {
    'POST /api/login': b => { me = USERS[b.who]; note('进入'); return { ...me, can: DEMO.can[me.role] }; },
    'GET /api/words': () => DEMO.words,
    'GET /api/reports': () => sheets.map(s => ({ id: s.id, status: s.status, created_at: s.created_at, patient: s.patient.name, kind: s.kind, hospital: s.hospital })),
    'POST /api/reports': () => no('这是演示网页，不会真的识别。要上传自己的图，请按说明在本机启动录入台'),
    'GET /api/audit': () => ({ good: true, title: '演示', text: `共 ${log.length} 条。演示网页不做真的校验；真应用里每条记录都带指纹，一条连着一条，改过就对不上`, last: { seq: log.length, mark: DEMO.mark }, rows: copy(log) }),
    'GET /api/people': () => sheets.filter(s => s.patient.name).map(s => ({ key: s.id, name: s.patient.name, id: s.patient.id, sheets: 1 })),
    'GET /api/numbers': () => {
      const read = sheets.filter(s => s.rows.length);
      const f = read.reduce((n, s) => n + 4 * s.rows.length + 2, 0), k = read.reduce((n, s) => n + s.rows.reduce((m, r) => m + Object.values(r.fields).filter(x => x.why.some(w => w !== 'spot' && w !== 'human')).length, 0), 0);
      const spots = sheets.flatMap(s => s.rows.filter(r => r.fields.result.why.includes('spot')));
      return { days: 7, sheets: read.length, unreadable: sheets.length - read.length, look_share: k / f, spot_checked: spots.length, spot_wrong: spots.filter(r => r.fields.result.edited).length,
        edited_without_warning: sheets.flatMap(s => s.rows.flatMap(r => Object.values(r.fields))).filter(x => x.edited && !x.why.some(w => w !== 'human')).length, median_minutes: null, write_failed: 0 };
    },
  };
  const one = {
    'GET ': s => show(s),
    'POST touch': (s, b) => {
      if ('gap' in b) s.gaps[b.gap].seen = me.name;
      else if (b.do === 'drop_row') s.rows = s.rows.filter(r => r.id !== b.row), s.order = s.order.filter(x => x !== b.row);
      else if (b.do === 'add_row') no('演示网页里不能加行，真应用可以');
      else if (b.do === 'edit') edit(s, b);
      else { const f = b.row === 'date' ? s.dates[b.field] : s.rows.find(r => r.id === b.row).fields[b.field]; if (f.value == null && b.field !== 'ref') no('这一格还是空的，请填上再确认'); f.seen = me.name; }
      return show(s);
    },
    'POST hand_over': (s, b) => { openOf(s).length && no('还有没处理的地方'); b.same_person || no('请先核对单子上的人就是眼前这位病人，并勾上'); Object.assign(s, { status: '待复核', entered_by: me.name, note: null }); note('核对完，交给复核', s.id, '已核对病人身份'); return {}; },
    'POST send_back': (s, b) => { b.note?.trim().length > 1 || no('请写明哪里不对'); Object.assign(s, { status: '复核退回', note: b.note }); s.rows.forEach(r => Object.values(r.fields).forEach(f => { if (f.why.length) f.seen = null; })); note('退回', s.id, b.note); return {}; },
    'POST submit': s => {
      const rec = DEMO.recorded[s.id], differ = s.rows.filter(r => rec.values[r.code] !== undefined && rec.values[r.code] !== (r.fields.result.op || '') + r.fields.result.value).length;
      const text = `演示：录好的结果是写入成功。真程序写进一台模拟的服务器，再读回来核对了 ${rec.compared} 个值，全部一致。` + (differ ? `你确认的数和录好的有 ${differ} 处不同，真应用会按你确认的写。` : '');
      Object.assign(s, { status: '已写入', reviewed_by: me.name, note: text }); note('提交', s.id, '录好的结果'); return { how: 'written', text };
    },
    'GET summary': s => ({ ...DEMO.recorded[s.id].summary, state: state[s.id] || '草稿' }),
    'POST summary': s => { state[s.id] = '已确认，可以发出'; note('确认摘要可以发出', s.id); return { ...DEMO.recorded[s.id].summary, state: state[s.id] }; },
    'POST reveal': () => no('演示网页里没有放没遮的图和号码。真应用会要求写原因，并记进操作记录'),
  };
  window.DEMO_API = async (method, path, body) => {
    if (routes[`${method} ${path}`]) return routes[`${method} ${path}`](body || {});
    const m = path.match(/^\/api\/reports\/([^/]+)\/?(.*)$/), f = m && one[`${method} ${m[2]}`];
    if (f) return f(get(decodeURIComponent(m[1])), body || {});
    const g = path.match(/^\/api\/people\/([^/]+)\/forget$/);
    if (g) { body.reason?.trim().length > 3 || no('请写明为什么删，至少四个字'); sheets.splice(sheets.findIndex(s => s.id === g[1]), 1); note('按人删除', g[1], '删掉 1 张单子；原因：' + body.reason); return { deleted: 1 }; }
    return no('演示网页里没有这一步');
  };
  window.DEMO_IMAGE = id => DEMO.images[id];
  window.DEMO_EXPORT = id => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([DEMO.recorded[id].fhir], { type: 'application/fhir+json' })); a.download = id + '.fhir.json'; a.click(); };
  window.DEMO_NOTE = '演示页：单子是程序画的，人和医院都是虚构的；识别结果是录好的，不会真的识别，也不联网';
  window.DEMO_START = 'entry';
})();
