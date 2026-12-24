// 录演示视频：驱动真的录入台走一遍。先启动录入台（python start.py --no-browser --data 临时文件夹），再跑：
//   node scripts/record_demo.cjs 图片路径 输出文件夹 改数清单.json
// 需要 Playwright（npm i playwright）。改数清单形如 {"血小板计数|result": "98"}：碰到这些格子就改成这个数，其余回车确认。
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const fs = require('fs');
const [, , photo, out, fixes, base = 'http://127.0.0.1:8686'] = process.argv;
const fix = JSON.parse(fs.readFileSync(fixes, 'utf8'));

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 850 }, recordVideo: { dir: out, size: { width: 1360, height: 850 } } });
  const p = await ctx.newPage(), t0 = Date.now(), marks = {};
  const mark = k => { marks[k] = (Date.now() - t0) / 1000; };
  const errors = [];
  p.on('pageerror', e => errors.push(String(e)));
  // 字幕只在录像时加，不是应用的一部分
  const say = async text => p.evaluate(t => {
    let d = document.getElementById('sub');
    if (!d) { d = document.createElement('div'); d.id = 'sub'; d.style.cssText = 'position:fixed;left:50%;top:64px;transform:translateX(-50%);z-index:99;background:#17262bee;color:#fff;font:600 19px/1.5 "Microsoft YaHei",sans-serif;padding:8px 22px;border-radius:10px;box-shadow:0 6px 24px #0005;pointer-events:none;white-space:nowrap'; document.body.append(d); }
    d.textContent = t;
  }, text);
  const wait = ms => p.waitForTimeout(ms);

  await p.goto(base); await wait(600);
  await p.click('[data-who=entry]'); await wait(500);
  await say('录入：上传一张手机拍的外院检验单'); await wait(1600);
  await p.setInputFiles('#file', photo);
  await p.waitForSelector('text=正在识别', { timeout: 15000 }); await say('程序在本机识别，不联网（等待时间已剪短）'); await wait(1500);
  mark('cut_from');
  await p.waitForSelector('#focus canvas', { timeout: 600000 }); await wait(400);
  mark('cut_to');
  await p.evaluate(() => { document.getElementById('sub').style.display = 'none'; }); await wait(300);
  await p.screenshot({ path: out + '/desk.png' });
  await p.evaluate(() => { document.getElementById('sub').style.display = ''; });
  await say('读成表格了。黄色的是没把握的，排在最前面，对着原图看'); await wait(3200);
  for (let i = 0; i < 60; i++) {
    const at = await p.evaluate(() => S.at && S.at[0] !== 'gap' && S.at[0] !== 'date' ? valueText('item', row(S.at[0]).fields.item) + '|' + S.at[1] : S.at ? S.at.join('|') : null);
    if (!at || !await p.$('#ok')) break;
    if (fix[at] !== undefined) {
      await say('这一格被人用笔改过，机器读不准：先向原医院核实，再照着改'); await wait(2300);
      const v = p.locator('#val');
      if (await v.evaluate(e => e.tagName) === 'SELECT') await v.selectOption(fix[at]); else { await v.fill(''); await v.pressSequentially(fix[at], { delay: 170 }); }
      await wait(900);
    } else { await say(i < 3 ? '没错就按回车，跳到下一处' : '一处一处看完'); await wait(i < 3 ? 1100 : 480); }
    await p.keyboard.press('Enter'); await wait(350);
    if (await p.$('#ok') && await p.evaluate(a => S.at && S.at[0] !== 'gap' && S.at[0] !== 'date' && valueText('item', row(S.at[0]).fields.item) + '|' + S.at[1] === a, at)) { await say('人改的数，程序也再对一遍账；对不上就再问一次'); await wait(2300); await p.click('#ok'); await wait(300); }
  }
  await say('全部看完，核对是不是本人，才能交给复核'); await wait(900);
  await p.check('#same'); await wait(700); await p.click('#hand'); await wait(1500);
  await say('复核：另一个人再看一遍，没错才写进系统'); await p.click('[data-who=review]'); await wait(2600);
  await p.click('#submit'); await wait(800); await p.click('#ask .main'); await p.waitForSelector('#summary .two', { timeout: 60000 });
  await say('写进本机的 FHIR 测试服务器，马上读回来逐项核对'); await wait(3000);
  await p.evaluate(() => document.querySelector('#summary').scrollIntoView({ block: 'center' })); await say('中英文摘要也要人确认，才能发出'); await wait(2200);
  await p.click('#send'); await wait(1700);
  await say('管理员：每一步都有记录，改过能查出来'); await p.click('[data-who=admin]'); await wait(3600);
  mark('end');
  await ctx.close(); await browser.close();
  fs.writeFileSync(out + '/marks.json', JSON.stringify({ ...marks, errors }));
  console.log(marks, errors);
})().catch(e => { console.error(e); process.exit(1); });
