// 用真浏览器把演示网页从头点到尾，有一步不对就报错。
//   PLAYWRIGHT=playwright 所在的位置 node scripts/check_page.cjs docs/demo.html [截图存到哪个文件夹]
const path = require('path');
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');

const [, , page = 'docs/demo.html', shots] = process.argv;
const must = (ok, text) => { if (!ok) throw new Error(text); };

(async () => {
  const browser = await chromium.launch();
  for (const [name, width, height] of [['电脑', 1440, 900], ['手机', 390, 844]]) {
    const p = await browser.newPage({ viewport: { width, height } });
    const errors = [], outside = [];
    p.on('pageerror', e => errors.push(e.message));
    p.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
    p.on('request', r => { if (!/^(file|data|blob):/.test(r.url())) outside.push(r.url()); });
    await p.goto('file://' + path.resolve(page).replace(/\\/g, '/').replace(/^(?!\/)/, '/'));
    const quiet = async step => {   // 每一步之后：没有报错、没有弹出错误、不会左右晃
      await p.waitForTimeout(150);
      must(!errors.length, `${name}，${step}：${errors[0]}`);
      const wide = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      must(wide <= 1, `${name}，${step}：横向超出 ${wide} 像素`);
      const said = await p.evaluate(() => { const t = document.getElementById('toast'); return t && t.className ? t.textContent : ''; });
      must(!/undefined|null|not a function/.test(said), `${name}，${step}：弹出"${said}"`);
    };
    await p.waitForSelector('[data-open]');
    const ids = await p.$$eval('[data-open]', list => list.map(b => b.dataset.open));
    must(ids.length >= 3, '单子太少');
    let refused = 0;
    for (const id of ids) {   // 每张都打开看：要么有表格，要么说清楚读不了、怎么办
      await p.click(`[data-open="${id}"]`);
      await quiet('打开 ' + id);
      const [status, rows, text] = await p.evaluate(() => [S.sheet.status, S.sheet.rows.length, document.getElementById('main').textContent]);
      if (status === '读不了') { refused++; must(text.includes('重拍') && !text.includes('正在识别'), id + ' 没说清楚怎么办'); } else must(rows > 5 && await p.$('#focus'), id + ' 没有表格');
    }
    must(refused === 1, '应该有一张拒读的');
    await p.click(`[data-open="${ids[0]}"]`);
    for (let i = 0; i < 60 && await p.evaluate(() => S.sheet.open.length); i++) { await p.click('#ok'); await p.waitForTimeout(60); }
    await quiet('录入核对');
    await p.locator('td .cell').last().scrollIntoViewIfNeeded();   // 点表格最下面的格子，放大图和改数的框要滚到眼前
    await p.locator('td .cell').last().click();
    await p.waitForTimeout(100);
    const seen = await p.evaluate(() => { const r = document.getElementById('focus').getBoundingClientRect(); return r.top >= document.querySelector('.top').offsetHeight - 1 && r.top < innerHeight / 2; });
    must(seen, name + '：点了表格下面的格子，改数的框在屏幕外面');
    must(await p.evaluate(() => S.sheet.open.length) === 0, '要看的没看完');
    await p.check('#same');
    await p.click('#hand');
    await quiet('交给复核');
    await p.click('[data-who=review]');
    await p.click(`[data-open="${ids[0]}"]`);
    await quiet('复核');
    await p.click('#submit');
    await p.click('#ask .main');
    await p.waitForSelector('#summary .two');
    await quiet('提交、出摘要');
    must((await p.textContent('#summary')).includes('不是诊断'), '摘要里没写不是诊断');
    await p.click('#send');
    const [file] = await Promise.all([p.waitForEvent('download'), p.click('#export')]);
    must(file.suggestedFilename().endsWith('.json'), '没导出文件');
    await p.click('[data-who=admin]');
    await quiet('管理员');
    must((await p.textContent('#main')).includes('确认摘要可以发出'), '操作记录里少了一步');
    if (shots) await p.screenshot({ path: path.join(shots, name + '.png'), fullPage: true });
    must(!outside.length, '网页连了外面：' + outside[0]);
    console.log(name, width + '×' + height, '：', ids.length, '张都打得开，录入、复核、提交、摘要、导出、管理员各走一遍，没有报错，不联网');
    await p.close();
  }
  await browser.close();
})().catch(e => { console.error('没通过：' + e.message); process.exit(1); });
