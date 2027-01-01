// Standalone local acceptance test. Uses a temporary encrypted store and synthetic PNGs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {once} = require('node:events');

(async () => {
  const child = spawn('.venv/bin/python', ['-B','tests/test_photo_uploads.py'], {
    env: {PATH:process.env.PATH, HOME:os.homedir(), PYTHONPATH:process.cwd()}, stdio:['ignore','pipe','inherit']
  });
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'picker-'));
  let browser;
  try {
    const [line] = await once(child.stdout, 'data');
    const origin = line.toString().trim();
    browser = await chromium.launch();
    const page = await browser.newPage();
    page.setDefaultTimeout(12000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const gallery = origin + '/view/8772/';
    await page.goto(gallery);
    const png = async color => Buffer.from(await page.evaluate(value => {
      const canvas = document.createElement('canvas');
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = value;
      ctx.fillRect(0,0,300,150);
      return canvas.toDataURL().split(',')[1];
    },color), 'base64');
    const a = await png('orange'), b = await png('navy');
    const open = () => page.click('#pm-open');
    const status = text => page.locator('#pm-status').filter({hasText:text}).waitFor();
    const choose = async (kind, files) => {
      const picker = page.waitForEvent('filechooser');
      await page.click('[data-' + kind + ']');
      await (await picker).setFiles(files);
    };
    await open();
    await choose('files', [a,b].map((buffer,i)=>({name:i+'.png',mimeType:'image/png',buffer})));
    await status('2 selected');
    assert.equal(await page.locator('#pm-list .pm-card').count(), 2);
    await page.locator('.pm-zoom').first().click();
    await page.waitForFunction(() => document.querySelector('#pm-view img').naturalWidth > 0);
    await page.click('#pm-view button');
    await page.click('#pm-none');
    assert(await page.isDisabled('#pm-start'));
    await page.click('#pm-all');
    await page.click('#pm-start');
    await status('Processing');
    await page.click('#pm-cancel');
    await status('Import cancelled');
    fs.mkdirSync(path.join(dir,'sub'));
    fs.writeFileSync(path.join(dir,'sub','inside.png'), a);
    fs.writeFileSync(path.join(dir,'outside.png'), b);
    fs.writeFileSync(path.join(dir,'other.txt'), 'ignore');
    await choose('folder', dir);
    await status('2 selected');
    await status('1 unsupported');
    await choose('files', [
      {name:'copy.png',mimeType:'image/png',buffer:a},
      {name:'invalid.png',mimeType:'image/png',buffer:Buffer.from('invalid')},
      {name:'Screenshot 123.png',mimeType:'image/png',buffer:await png('red')}
    ]);
    await status('3 selected');
    await status('1 unreadable');
    await page.selectOption('#pm-filter', 'duplicate');
    assert.equal(await page.locator('#pm-list li:visible').count(), 1);
    assert(await page.locator('#pm-list li:visible input').isDisabled());
    await page.selectOption('#pm-filter', 'new');
    const screenshot = page.locator('#pm-list li').filter({hasText:'Screenshot 123.png'});
    assert.equal(await screenshot.locator('select').inputValue(), 'screens');
    await screenshot.locator('input').uncheck();
    await status('2 selected');
    await page.selectOption('#pm-apply','chats');
    await page.locator('#pm-list li:visible select').first().selectOption('signatures');
    await page.fill('#pm-label', 'Chromium Spring');
    await page.click('#pm-start');
    await status('2 imported');
    await page.click('#pm-status a');
    await page.waitForURL(gallery + 'photos/?recent=1');
    assert.equal(await page.locator('.ks-import-grid .ks-new').count(), 2);
    await page.selectOption('select[name=cat]', 'signatures');
    await page.click('.ks-imports button');
    await page.waitForURL(/cat=signatures/);
    assert.equal(await page.locator('.ks-import-grid a').count(), 1);
    await page.click('.ks-import-grid a');
    await page.waitForFunction(() => document.querySelector('.detail img')?.naturalWidth > 0);
    assert.match(await page.locator('h1').innerText(), /Chromium Spring/);
    for (const slug of ['signatures','chats','timeline']) {
      await page.goto(gallery + slug + '/');
      const expected = slug === 'timeline' ? 2 : 1;
      await page.waitForFunction(n => [...document.querySelectorAll('.album img')]
        .filter(image => image.naturalWidth > 0).length === n, expected);
    }
    await page.goto(gallery);
    assert.match(await page.locator('article').innerText(), /3 originals/);
    await open();
    await page.getByText("Refresh status", {exact:true}).click();
    await page.waitForSelector("#pm-receipts summary:has-text('Backup pending')");
    await page.click('#pm-receipts summary');
    await page.waitForFunction(() => [...document.querySelectorAll('#pm-receipts img')]
      .filter(img => img.naturalWidth > 0).length === 2);
    assert.equal(await page.locator('#pm-receipts button[title*="Signature"]').count(), 1);
    assert.equal(await page.locator('#pm-receipts button[title*="Conversation"]').count(), 1);
    await page.locator('#pm-receipts details button').first().click();
    await page.waitForFunction(() => document.querySelector('.pm-large')?.naturalWidth > 0);
    await page.click('#pm-receipts summary');
    await page.setViewportSize({width:375,height:690});
    const transfer = await page.evaluateHandle(data => {
      const dt = new DataTransfer();
      dt.items.add(new File([Uint8Array.from(data)],'repeat.png',{type:'image/png'}));
      return dt;
    },Array.from(a));
    await page.dispatchEvent('#pm-drop','drop',{dataTransfer:transfer});
    await status('1 duplicate');
    assert(await page.isDisabled('#pm-start'));
    assert.equal(await page.locator('.pm-badge').innerText(),'Already in library');
    assert(await page.locator('#pm-add').evaluate(d => d.scrollWidth <= d.clientWidth));
    await choose('files', [{name:'Screenshot 123.png',mimeType:'image/png',buffer:await png('red')}]);
    await status('1 selected');
    assert.equal(await page.locator('#pm-list input:checked').count(),1);
    await page.click('#pm-cancel');
    assert.deepEqual(errors, []);
    console.log('Files, cancellation, nested folder, encrypted commit, drag/drop, mobile and duplicate retry passed.');
  } finally {
    if (browser) await browser.close();
    child.kill();
    fs.rmSync(dir, {recursive:true,force:true});
  }
})().catch(e => {console.error(e); process.exitCode=1;});
