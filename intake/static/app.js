'use strict';
// 界面。真应用和演示网页用同一份：真应用调本机接口，演示网页把 window.DEMO_API 换成录好的数据。
const $ = (q, el = document) => el.querySelector(q);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const FIELDS = ['item', 'result', 'unit', 'ref'];
const FIELD_NAME = { item: '项目', result: '结果', unit: '单位', ref: '参考范围', sampled: '采样时间', reported: '报告时间', hospital: '医院名', name: '姓名', sex: '性别', age: '年龄', id: '号码', phone: '电话' };
const S = { me: null, words: null, list: [], id: null, sheet: null, at: null, zoom: 1, image: null, plain: false, clear: {}, waiting: null };

async function api(method, path, body) {
  if (window.DEMO_API) return window.DEMO_API(method, path, body);
  const opt = { method, headers: {} };
  if (body instanceof FormData) opt.body = body;
  else if (body) { opt.body = JSON.stringify(body); opt.headers['Content-Type'] = 'application/json'; }
  let r;
  try { r = await fetch(path, opt); } catch { throw new Error('连不上录入台，请看看程序是不是还开着'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || `出错了（${r.status}）`);
  return j;
}

let toastTimer;
function toast(text) {
  const t = $('#toast');
  t.textContent = text; t.className = 'on';
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.className = ''; }, 3600);
}
const tryDo = f => async (...a) => { try { return await f(...a); } catch (e) { toast(e.message); } };

function ask(title, hint, okText, opts = {}) {
  return new Promise(done => {
    const d = $('#ask');
    d.innerHTML = `<form method="dialog"><h2>${esc(title)}</h2><p class="muted">${esc(hint)}</p>
      ${opts.noInput ? '' : `<textarea rows="2" aria-label="${esc(title)}" placeholder="${esc(opts.placeholder || '')}"></textarea>`}
      <div class="row"><button value="no" formnovalidate>算了</button><button class="main" value="yes">${esc(okText)}</button></div></form>`;
    d.onclose = () => done(d.returnValue === 'yes' ? (opts.noInput ? true : $('textarea', d).value) : null);
    d.returnValue = 'no';
    d.showModal();
  });
}

const can = a => S.me && S.me.can.includes(a);
const row = id => S.sheet.rows.find(r => r.id === id);
const fieldOf = at => !at ? null : at[0] === 'date' ? S.sheet.dates[at[1]] || { value: S.sheet.hospital, why: [], text: '' } : at[0] === 'patient' ? S.sheet.patient_fields[at[1]] || { why: [] } : at[0] === 'gap' ? S.sheet.gaps[at[1]] : row(at[0])?.fields[at[1]];
const isOpen = (r, f) => S.sheet.open.some(o => o[0] === r && String(o[1]) === String(f));
const unitText = u => u == null ? '' : u === '' ? '（无）' : S.words.show[u] || u;
const refText = f => f.low != null && f.high != null ? `${f.low}–${f.high}` : f.high != null ? `不高于 ${f.high}` : f.low != null ? `不低于 ${f.low}` : '';
function valueText(kind, f, r) {
  if (kind === 'item') { const it = S.words.items.find(i => i.code === f.value); return it ? it.zh : f.text; }
  if (kind === 'result') return f.value == null ? '' : (f.op || '') + f.value;
  if (kind === 'unit') return unitText(f.value);
  if (kind === 'ref') return refText(f);
  return f.value || '';
}
const LEVEL = { H: ['H', '↑ 偏高'], L: ['L', '↓ 偏低'], N: ['', '在范围内'] };
const TODO = { '待录入核对': 'todo', '复核退回': 'todo', '待复核': 'todo', '写入没成功': 'fail', '读不了': 'fail', '已写入': 'done', '已存成文件': 'done' };

// ---------- 进门、列表 ----------
function drawWho() {
  const names = { entry: '录入', review: '复核', admin: '管理员' };
  $('#who').innerHTML = Object.entries(names).map(([k, v]) => `<button data-who="${k}" aria-pressed="${S.me?.role === v}">${v}</button>`).join('');
}
$('#who').onclick = tryDo(async e => { const w = e.target.dataset.who; if (w) await enter(w); });

async function enter(who) {
  S.me = await api('POST', '/api/login', { who });
  S.words = S.words || await api('GET', '/api/words');
  S.image = null;
  drawWho();
  scrollTo(0, 0);
  if (S.me.role === '管理员') return drawAdmin();
  await refresh();
  const pick = S.list.find(x => x.id === S.id) || S.list.find(x => (S.me.role === '复核' ? ['待复核', '写入没成功'] : ['待录入核对', '复核退回']).includes(x.status)) || S.list[0];
  if (pick) await open(pick.id); else draw();
}

async function refresh() {
  S.list = await api('GET', '/api/reports');
  if (S.waiting) { clearTimeout(S.waiting); S.waiting = null; }
  if (S.list.some(x => x.status === '识别中')) {
    S.waiting = setTimeout(tryDo(async () => {
      const was = S.sheet?.status;
      await refresh();
      if (S.id && was === '识别中') await open(S.id); else drawList();
    }), 1200);
  }
}

async function open(id) {
  S.id = id;
  S.sheet = await api('GET', '/api/reports/' + id);
  S.image = null; S.plain = false; S.clear = {}; S.zoom = 1;
  S.at = queue()[0] || null;
  draw();
}

function queue() {
  if (!S.sheet?.rows) return [];
  const rank = o => o[0] === 'patient' ? -2 : o[0] === 'date' ? -1 : o[0] === 'gap' ? 9998 : S.sheet.order.indexOf(o[0]);
  return S.sheet.open.map((o, i) => [o, i]).sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1]).map(x => x[0]);
}

function listHtml() {
  const up = can('upload') ? `<label class="drop" id="drop"><b>＋ 上传检验单照片</b><span class="muted">点这里选图，或把图拖进来</span><input type="file" accept="image/*" id="file"></label>` : '';
  return `<div class="sheets" aria-label="单子列表">${up}${S.list.map(x => `<button data-open="${esc(x.id)}" aria-current="${x.id === S.id}">
    ${esc(x.kind || '新单子')} ${esc(x.patient || '')} <span class="state ${TODO[x.status] || ''}">${x.status === '识别中' ? '<i class="spin"></i>' : ''}${esc(x.status)}</span>
    <small>${esc(x.hospital || (x.status === '识别中' ? '正在识别' : '没读出医院名'))} ${esc((x.created_at || '').slice(5, 16).replace('T', ' '))}</small></button>`).join('')}</div>`;
}
function drawList() { const el = $('.sheets'); if (el) { el.outerHTML = listHtml(); bindList(); } }
function bindList() {
  document.querySelectorAll('[data-open]').forEach(b => { b.onclick = tryDo(() => open(b.dataset.open)); });
  const drop = $('#drop'); if (!drop) return;
  const send = tryDo(async file => {
    if (!file) return;
    const f = new FormData(); f.append('file', file);
    const r = await api('POST', '/api/reports', f);
    if (!r.fresh) toast('这张图以前传过，直接打开原来那张');
    await refresh(); await open(r.id);
  });
  $('#file').onchange = e => send(e.target.files[0]);
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
  drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove('over'); send(e.dataTransfer.files[0]); };
}

// ---------- 核对台 ----------
function draw() {
  const m = $('#main'), s = S.sheet;
  if (!S.list.length || !s) {
    m.innerHTML = listHtml() + `<div class="card hello"><h2>${can('upload') ? '上传一张检验单照片开始' : '还没有单子'}</h2><p>程序先把照片读成表格；没把握的地方标成"要人看"，由录入的人对着原图改；复核的人看过、点了提交，才写进系统。</p></div>`;
    return bindList();
  }
  if (!s.rows.length) {
    m.innerHTML = listHtml() + `<div class="card hello"><h2>${s.status === '识别中' ? '<i class="spin"></i>正在识别，通常要十几秒' : '这张没读出来，请重拍'}</h2>${(s.advice || []).map(a => `<p>${esc(a)}</p>`).join('')}</div>`;
    return bindList();
  }
  m.innerHTML = listHtml() + `<div class="desk">
    <section class="card photo" aria-label="原图"><div class="bar"><h2>原图</h2>
      ${can('reveal') && !S.plain ? '<button id="plain">看没遮的原图</button>' : ''}<button id="out" aria-label="缩小">－</button><button id="in" aria-label="放大">＋</button></div>
      <div class="hold"><div class="in" style="width:${S.zoom * 100}%"><img id="img" alt="检验单照片，姓名、证件号、电话已遮住"><svg viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true"></svg></div></div>
      <p class="muted">黄框是要人看的地方，点一下就跳过去。</p></section>
    <section class="card" aria-label="识别结果" id="side"></section></div>${footHtml()}`;
  bindList(); bindFoot();
  const img = $('#img');
  img.onload = () => { S.image = img; drawBoxes(); drawCrop(); };
  img.src = S.plain || `${window.DEMO_IMAGE ? window.DEMO_IMAGE(S.id) : `/api/reports/${encodeURIComponent(S.id)}/image`}`;
  $('#in').onclick = () => zoom(1.4); $('#out').onclick = () => zoom(1 / 1.4);
  if ($('#plain')) $('#plain').onclick = tryDo(async () => { if (await reveal('没遮的原图', ['image'])) draw(); });
  drawSide();
}
// 看明文：写一次原因，要看的几样各记一条
async function reveal(title, what) {
  const why = await ask(`看${title}`, '姓名、号码、电话会显示出来。请写明原因，这一次会记进操作记录。', '看', { placeholder: '例如：核对病人身份' });
  if (why === null) return false;
  for (const w of what) {
    const r = await api('POST', `/api/reports/${S.id}/reveal`, { what: w, reason: why });
    if (w === 'image') { S.plain = r.image; S.image = null; } else S.clear[w] = r.text || '';
  }
  return true;
}
function zoom(k) { S.zoom = Math.min(5, Math.max(1, S.zoom * k)); $('.photo .in').style.width = S.zoom * 100 + '%'; showOnPhoto(); }

// 框比字大一圈，别压着字
function wider(p) {
  const c = [0, 1].map(i => (p[0][i] + p[1][i] + p[2][i] + p[3][i]) / 4), up = [0, 1].map(i => (p[0][i] - p[3][i]) * .3), side = [0, 1].map(i => (p[1][i] - p[0][i]) / Math.max(1e-9, Math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1])) * Math.hypot(...up));
  return p.map((q, k) => [0, 1].map(i => q[i] + (k < 2 ? up[i] : -up[i]) + (k === 0 || k === 3 ? -side[i] : side[i])));
}
function drawBoxes() {
  const s = S.sheet, out = [];
  const add = (at, f) => {
    if (!f?.poly) return;
    const now = S.at && S.at[0] === at[0] && String(S.at[1]) === String(at[1]);
    const flagged = at[0] === 'gap' || f.why?.length;
    if (!now && !flagged) return;
    out.push([now, `<polygon data-at="${at.join('|')}" class="${now ? 'now' : f.seen ? 'seen' : ''}" points="${wider(f.poly).map(p => p.join(',')).join(' ')}"/>`]);
  };
  s.rows.forEach(r => FIELDS.forEach(k => add([r.id, k], r.fields[k])));
  Object.keys(s.dates).forEach(k => add(['date', k], s.dates[k]));
  Object.keys(s.patient_fields || {}).forEach(k => add(['patient', k], s.patient_fields[k]));
  s.gaps.forEach((g, i) => add(['gap', i], g));
  out.sort((a, b) => a[0] - b[0]);
  $('.photo svg').innerHTML = out.map(x => x[1]).join('');
  $('.photo svg').onclick = e => { const a = e.target.dataset?.at; if (a) { select(a.split('|')); showFocus(); } };
}
function showOnPhoto() {
  const f = fieldOf(S.at), hold = $('.photo .hold'), box = $('.photo .in');
  if (!f?.poly || !hold) return;
  const cx = (f.poly[0][0] + f.poly[2][0]) / 2 * box.clientWidth, cy = (f.poly[0][1] + f.poly[2][1]) / 2 * box.clientHeight;
  hold.scrollTo({ left: cx - hold.clientWidth / 2, top: cy - hold.clientHeight / 2 });
}
function drawCrop() {
  const c = $('#crop'), f = fieldOf(S.at);
  if (!c || !S.image) return;
  const W = c.width = c.clientWidth * devicePixelRatio, H = c.height = 96 * devicePixelRatio, g = c.getContext('2d');
  g.fillStyle = '#e8eef0'; g.fillRect(0, 0, W, H);
  if (!f?.poly) { g.fillStyle = '#50636a'; g.font = `${14 * devicePixelRatio}px sans-serif`; g.fillText('这一处在图上没有对应的位置', 14 * devicePixelRatio, H / 2); return; }
  const w = S.image.naturalWidth, h = S.image.naturalHeight, p = f.poly.map(([x, y]) => [x * w, y * h]);
  const a = Math.atan2(p[1][1] - p[0][1], p[1][0] - p[0][0]), cx = (p[0][0] + p[2][0]) / 2, cy = (p[0][1] + p[2][1]) / 2;
  const bw = Math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1]), bh = Math.hypot(p[3][0] - p[0][0], p[3][1] - p[0][1]);
  const k = Math.min(W / (bw * 1.5 + bh * 3), H / (bh * 2.3));
  g.translate(W / 2, H / 2); g.scale(k, k); g.rotate(-a); g.translate(-cx, -cy);
  g.imageSmoothingQuality = 'high'; g.drawImage(S.image, 0, 0);
  g.strokeStyle = '#00808f'; g.lineWidth = 2.5 * devicePixelRatio / k; g.beginPath(); p.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); g.closePath(); g.stroke();
}

function cell(r, k) {
  const f = r.fields[k], open = isOpen(r.id, k), now = S.at && S.at[0] === r.id && S.at[1] === k;
  const cls = [open ? 'look' : '', !open && f.why.length ? 'seen' : '', f.edited ? 'changed' : '', now ? 'now' : ''].join(' ');
  const text = valueText(k, f, r);
  return `<td><button class="cell ${cls}" data-at="${r.id}|${k}" title="${esc(f.why.map(w => S.words.why[w] || w).join('；'))}">${esc(text) || '<span class="muted">空</span>'}</button></td>`;
}
function groupOf(r) { return FIELDS.some(k => r.fields[k].why.length) ? 0 : r.level === 'H' || r.level === 'L' ? 1 : 2; }

function drawSide() {
  const s = S.sheet, left = S.sheet.open.length, p = s.patient, edit = canEdit();
  const names = ['先看这些：机器没把握，或者不合理', '偏高、偏低的，也顺手对一眼', '其余：机器有把握'];
  const groups = [[], [], []];
  s.order.map(row).filter(Boolean).forEach(r => groups[groupOf(r)].push(r));
  const secret = (k, label) => `<span><span class="k">${label}</span><b class="${isOpen('patient', k) ? 'todo' : ''}">${esc(S.clear[k] ?? (p[k] || '没读到'))}</b>${k in S.clear ? (edit ? ` <button class="plain" data-at="patient|${k}">改</button>` : '')
    : p[k] && can('reveal') ? ` <button class="plain" data-reveal="${k}">看明文</button>` : edit ? ` <button class="plain" data-at="patient|${k}">补上</button>` : ''}</span>`;
  const open1 = k => `<button class="plain" data-at="patient|${k}">${esc(p[k] || '没读到')}</button>`;
  const date = k => `<span><span class="k">${FIELD_NAME[k]}</span><button class="cell plain ${isOpen('date', k) ? 'look' : ''}" data-at="date|${k}">${esc(s.dates[k].value || '没读到')}</button></span>`;
  $('#side').innerHTML = `
    ${s.note ? `<p class="said ${s.status === '已写入' || s.status === '已存成文件' ? 'good' : s.status === '待复核' ? '' : 'bad'}">${s.note.startsWith(s.status) ? '' : esc(s.status) + '：'}${esc(s.note)}</p>` : ''}
    ${(s.advice || []).map(a => `<p class="said warn">${esc(a)}</p>`).join('')}
    <div class="who-line">${secret('name', '姓名')}<span><span class="k">性别年龄</span>${edit ? open1('sex') + open1('age') : `<b>${esc(p.sex || '')} ${esc(p.age || '')}</b>`}</span>${secret('id', '号码')}${secret('phone', '电话')}</div>
    <div class="who-line" style="margin-top:4px"><span><span class="k">来自</span>${edit ? `<button class="cell plain ${isOpen('date', 'hospital') ? 'look' : ''}" data-at="date|hospital">${esc(s.hospital || '没认出院名')}</button>` : `<b>${esc(s.hospital || '没认出院名')}</b>`}</span>${date('sampled')}${date('reported')}</div>
    <div id="focus"></div>
    <table><thead><tr><th style="width:36%">项目</th><th>结果</th><th>单位</th><th>参考范围</th><th>比范围</th></tr></thead><tbody>
    ${groups.map((g, i) => g.length ? `<tr class="group"><td colspan="5">${names[i]}（${g.length} 行）</td></tr>` + g.map(r => `<tr>${FIELDS.map(k => cell(r, k)).join('')}<td><span class="${(LEVEL[r.level] || [''])[0]}">${(LEVEL[r.level] || ['', '—'])[1]}</span></td></tr>`).join('') : '').join('')}
    </tbody></table>
    ${edit ? '<p><button id="add">单子上有、表里没有？加一行</button></p>' : ''}
    <p class="muted">「比范围」只是把结果和单子上印的参考范围比高低，不是诊断。识别用了 ${esc(s.seconds)} 秒${s.asked_model ? `，有 ${s.asked_model} 行问过本机大模型` : ''}。</p>
    <div id="summary"></div>`;
  $('#side').querySelectorAll('[data-at]').forEach(b => { b.onclick = () => { select(b.dataset.at.split('|')); showFocus(); }; });
  $('#side').querySelectorAll('[data-reveal]').forEach(b => { b.onclick = tryDo(async () => { if (await reveal(FIELD_NAME[b.dataset.reveal], [b.dataset.reveal])) drawSide(); }); });
  if ($('#add')) $('#add').onclick = tryDo(async () => { await touch({ do: 'add_row' }); select([S.sheet.rows.at(-1).id, 'item']); showFocus(); });
  drawFocus();
  if (['已写入', '已存成文件'].includes(s.status) && can('summary')) drawSummary();
}
const canEdit = () => can('edit') && ['待录入核对', '复核退回'].includes(S.sheet.status);

function select(at) {
  S.at = at;
  document.querySelectorAll('.cell.now').forEach(b => b.classList.remove('now'));
  document.querySelector(`.cell[data-at="${at.join('|')}"]`)?.classList.add('now');
  drawFocus(); if (S.image) drawBoxes(); showOnPhoto();
}
// 点的是表格下面的格子时，放大图和改数的框在上面看不见：滚过去
function showFocus() {
  const top = $('.top').offsetHeight + 8, foot = $('.foot')?.offsetHeight || 0, r = $('#focus').getBoundingClientRect();
  if (r.top < top || r.bottom > innerHeight - foot) scrollBy({ top: r.top - top });
}

function drawFocus() {
  const box = $('#focus'), f = fieldOf(S.at), q = queue();
  if (!box) return;
  if (!f) { box.innerHTML = q.length ? '' : canEdit() ? '<p class="said good" style="margin-top:12px">要看的都看完了。核对好病人身份，就可以交给复核。</p>' : ''; return; }
  const [rid, k] = S.at, r = ['date', 'gap', 'patient'].includes(rid) ? null : row(rid), open = isOpen(rid, k);
  const hidden = rid === 'patient' && ['name', 'id', 'phone'].includes(k) && !(k in S.clear);   // 要先写原因看到明文，才能核对
  // 理由最多说三条，最要紧的在前
  const first = ['ink', 'strike', 'uneven', 'two_numbers', 'tail_arrow', 'impossible', 'decimal', 'range_odd', 'sum', 'arrow_mismatch', 'no_arrow', 'far'];
  const rank = w => (first.indexOf(w) + 99) % 99, list = [...(f.why || [])].sort((a, b) => rank(a) - rank(b));
  const why = list.slice(0, 3).map(w => S.words.why[w] || w).join('；');
  const i = q.findIndex(o => o[0] === rid && String(o[1]) === String(k));
  const title = rid === 'gap' ? '这里可能漏了一行' : rid === 'date' || rid === 'patient' ? FIELD_NAME[k] : `${valueText('item', r.fields.item)} 的${FIELD_NAME[k]}`;
  let input = '';
  if (canEdit() && rid !== 'gap' && !hidden) {
    if (rid === 'patient') input = `<input type="text" id="val" aria-label="${FIELD_NAME[k]}" autocomplete="off" value="${esc(S.clear[k] ?? S.sheet.patient[k] ?? '')}">`;
    else if (k === 'item') input = `<select id="val" aria-label="项目"><option value="">请选择项目</option>${S.words.items.map(it => `<option value="${esc(it.code)}" ${it.code === f.value ? 'selected' : ''}>${esc(it.zh)}（${esc(it.code)}）</option>`).join('')}</select>`;
    else if (k === 'unit') {
      const first = S.words.items.find(it => it.code === r.code)?.units || [], all = [...first, ...S.words.units.filter(u => !first.includes(u))];
      input = `<select id="val" aria-label="单位">${f.value == null ? '<option value="?">请选择单位</option>' : ''}${all.map(u => `<option value="${esc(u || '（无）')}" ${u === f.value ? 'selected' : ''}>${esc(unitText(u))}</option>`).join('')}</select>`;
    } else input = `<input type="text" id="val" aria-label="${FIELD_NAME[k]}" autocomplete="off" value="${esc(k === 'ref' ? (f.low != null && f.high != null ? `${f.low}-${f.high}` : f.high != null ? '<' + f.high : f.low != null ? '>' + f.low : '') : valueText(k, f, r))}">`;
  }
  box.innerHTML = `<div class="card focus ${open ? '' : 'calm'}"><div class="who-line"><b>${esc(title)}</b><span class="muted">${open && i >= 0 ? `还剩 ${q.length} 处要看` : open ? '' : f.why?.length ? '已处理' : '机器有把握'}</span></div>
    <canvas id="crop" aria-label="原图这一格放大"></canvas>
    ${why ? `<p class="why">${esc(why)}</p>` : rid === 'gap' ? '<p class="why">行距忽然变大，中间可能有一行没认出来。没有漏就点"没错"，漏了就在下面加一行。</p>' : ''}
    ${f.text && rid !== 'gap' ? `<p class="muted">机器读到的原文：${esc(f.text)}</p>` : ''}
    ${canEdit() && hidden ? `<div class="fix"><button class="main" id="show">写原因，看明文再核对</button></div>` : canEdit() ? `<div class="fix">${input}<button class="main" id="ok">${open ? '没错，下一处' : '确定'}</button>${r ? '<button id="drop-row">这一行不是检验项目，删掉</button>' : ''}</div><p class="muted">改了数再按回车，就按改后的存；没改直接回车，表示原来的没错。</p>` : ''}</div>`;
  drawCrop();
  if (!canEdit()) return;
  if (hidden) { $('#show').onclick = tryDo(async () => { const at = S.at; if (await reveal(FIELD_NAME[k], [k, 'image'])) { draw(); select(at); } }); return; }
  const val = $('#val'), was = val?.value;
  const go = tryDo(async () => {
    const changed = val && val.value !== was;
    if (rid === 'patient' && changed && k in S.clear) S.clear[k] = val.value.trim();
    await touch(rid === 'gap' ? { gap: k, do: 'ok' } : { row: rid, field: k, do: changed ? 'edit' : 'ok', value: val?.value });
    if (changed && isOpen(rid, k)) { toast('改后的数还有疑问，请再看一眼'); return select(S.at); }
    const next = queue()[0];
    if (next) select(next); else { S.at = null; drawSide(); if (S.image) drawBoxes(); }
  });
  if (val) val.oninput = () => { $('#ok').textContent = val.value !== was ? '改成这个' : open ? '没错，下一处' : '确定'; };
  $('#ok').onclick = go;
  if (val) val.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); go(); } };
  if ($('#drop-row')) $('#drop-row').onclick = tryDo(async () => { await touch({ row: rid, do: 'drop_row' }); S.at = queue()[0] || null; drawSide(); if (S.image) drawBoxes(); });
  if (val && matchMedia('(min-width: 901px)').matches) { val.focus({ preventScroll: true }); val.select?.(); }
}
async function touch(body) {
  S.sheet = await api('POST', `/api/reports/${S.id}/touch`, body);
  drawSide(); updateFoot(); if (S.image) drawBoxes();
}

// ---------- 底栏 ----------
function footHtml() {
  const s = S.sheet;
  if (canEdit()) return `<div class="foot"><span class="grow" id="left"></span><label><input type="checkbox" id="same">我已核对：单子上的人就是眼前这位病人</label><button class="main" id="hand">交给复核</button></div>`;
  if (can('submit') && ['待复核', '写入没成功'].includes(s.status)) return `<div class="foot"><span class="grow muted">录入：${esc(s.entered_by)}。复核的人不改数，有错就退回。</span><button id="back">有错，退回</button><button class="main" id="submit">没错，写进系统</button></div>`;
  if (can('export') && ['已写入', '已存成文件'].includes(s.status)) return `<div class="foot"><span class="grow muted">录入：${esc(s.entered_by)}；复核：${esc(s.reviewed_by)}</span><button id="export">导出 FHIR 文件</button></div>`;
  return '';
}
function updateFoot() {
  const left = $('#left'); if (!left) return;
  const n = S.sheet.open.length;
  left.innerHTML = n ? `<b>还有 ${n} 处要看</b>` : '<b>要看的都看完了</b>';
  $('#hand').disabled = n > 0 || !$('#same').checked;
}
function bindFoot() {
  if ($('#hand')) {
    updateFoot();
    $('#same').onchange = updateFoot;
    $('#hand').onclick = tryDo(async () => { await api('POST', `/api/reports/${S.id}/hand_over`, { same_person: $('#same').checked }); toast('已交给复核。换成「复核」身份继续'); await refresh(); await open(S.id); });
  }
  if ($('#back')) $('#back').onclick = tryDo(async () => {
    const note = await ask('退回给录入', '写明哪里不对，录入的人会看到。', '退回', { placeholder: '例如：血小板那一行请再对一遍' });
    if (note === null) return;
    await api('POST', `/api/reports/${S.id}/send_back`, { note }); await refresh(); await open(S.id);
  });
  if ($('#submit')) $('#submit').onclick = tryDo(async () => {
    if (!await ask('写进系统', '写进去以后，程序会马上读回来逐项核对。', '写进去', { noInput: true })) return;
    $('#submit').disabled = true;
    const r = await api('POST', `/api/reports/${S.id}/submit`); toast(r.text); await refresh(); await open(S.id);
  });
  if ($('#export')) $('#export').onclick = tryDo(async () => { if (window.DEMO_EXPORT) return window.DEMO_EXPORT(S.id); location.href = `/api/reports/${S.id}/fhir`; });
}

async function drawSummary() {
  const show = r => { $('#summary').innerHTML = `<h3>给病人的摘要 <span class="state ${r.state === '草稿' ? 'todo' : 'done'}">${esc(r.state)}</span></h3><div class="two"><p lang="zh-CN">${esc(r.zh)}</p><p lang="en">${esc(r.en)}</p></div>${r.state === '草稿' ? '<p><button class="main" id="send">看过了，可以发出</button> <span class="muted">这里只记一笔，不会真的发消息。</span></p>' : ''}`;
    if ($('#send')) $('#send').onclick = tryDo(async () => show(await api('POST', `/api/reports/${S.id}/summary`))); };
  try { show(await api('GET', `/api/reports/${S.id}/summary`)); } catch (e) { toast(e.message); }
}

// ---------- 管理员 ----------
async function drawAdmin() {
  const [n, a, p] = await Promise.all([api('GET', '/api/numbers'), api('GET', '/api/audit'), api('GET', '/api/people')]);
  const pct = x => x == null ? '—' : (x * 100).toFixed(1) + '%';
  $('#main').innerHTML = `<div class="stack"><section class="card"><h2>最近 ${n.days} 天</h2><div class="nums">
      <div><b>${n.sheets}</b>张读成了表格</div><div><b>${n.unreadable}</b>张没读出来，请人重拍</div><div><b>${pct(n.look_share)}</b>的字段要人看</div><div><b>${n.spot_wrong} / ${n.spot_checked}</b>随机抽查里，机器没提醒却读错的</div>
      <div><b>${n.edited_without_warning}</b>处没提醒、但被人改了</div><div><b>${n.median_minutes ?? '—'}</b>分钟，从上传到提交的中位数</div><div><b>${n.write_failed}</b>张写入没成功</div></div></section>
    <section class="card"><h2>操作记录</h2><p class="said ${a.good ? 'good' : 'bad'}">${esc(a.title || (a.good ? '没有被改过' : '有问题'))}：${esc(a.text)}</p>
      <p class="muted">请每天把末尾这一行抄到别处：第 ${a.last.seq} 条，${esc(a.last.mark.length > 16 ? a.last.mark.slice(0, 16) + '…' : a.last.mark)}。以后有人删掉末尾的记录，一比就知道。</p>
      <div class="wide"><table><thead><tr><th>第几条</th><th>时间</th><th>谁</th><th>做了什么</th><th>哪张单子</th><th>说明</th></tr></thead><tbody>
      ${a.rows.slice(0, 40).map(r => `<tr><td>${r.seq}</td><td>${esc(r.at.slice(5, 19).replace('T', ' '))}</td><td>${esc(r.actor)}</td><td>${esc(r.action)}</td><td>${esc(r.target)}</td><td>${esc(r.detail)}</td></tr>`).join('')}</tbody></table></div></section>
    <section class="card"><h2>按人删除</h2><p class="muted">连同图片、识别结果和存着的 FHIR 文件一起删掉，不能恢复。已经写进医院系统的，要在那边另走流程。</p>
      <div class="wide"><table><thead><tr><th>姓名</th><th>号码</th><th>单子</th><th></th></tr></thead><tbody>
      ${p.map(x => `<tr><td>${esc(x.name)}</td><td>${esc(x.id)}</td><td>${x.sheets} 张</td><td><button data-forget="${esc(x.key)}">删除</button></td></tr>`).join('') || '<tr><td colspan="4">没有存着任何人的信息</td></tr>'}</tbody></table></div></section></div>`;
  document.querySelectorAll('[data-forget]').forEach(b => { b.onclick = tryDo(async () => {
    const why = await ask('删除这个人的全部资料', '图片、结果、个人信息都会删掉，不能恢复。请写明原因。', '删除', { placeholder: '例如：病人本人要求' });
    if (why === null) return;
    const r = await api('POST', `/api/people/${b.dataset.forget}/forget`, { reason: why }); toast(`已删除 ${r.deleted} 张单子`); await drawAdmin();
  }); });
}

// ---------- 开始 ----------
(async () => {
  drawWho();
  if (window.DEMO_NOTE) { $('#demo-note').hidden = false; $('#demo-note').textContent = window.DEMO_NOTE; }
  $('#main').innerHTML = `<div class="card hello"><h2>先选一个身份</h2><p>录入：上传照片、对着原图改、确认。</p><p>复核：再看一遍，没错就写进系统，有错退回。</p><p>管理员：看操作记录和每周数字，按人删除资料。看不到病人的检验单。</p><p class="muted">演示用，不设密码。真要用，得接医院自己的登录。</p></div>`;
  if (window.DEMO_START) await tryDo(enter)(window.DEMO_START);
})();
addEventListener('resize', drawCrop);
