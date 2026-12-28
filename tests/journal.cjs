// Run with Node and Playwright. Synthetic archive pages, no live credentials.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const fixture = `<meta charset="utf-8"><link rel="stylesheet" href="/static/gallery.css">
<script type="module" src="/static/gallery.js"></script>
<article class="md-content__inner md-typeset">
<h1>Claim</h1><p><strong>succeeded</strong></p>
<table><thead><tr><th>Detail</th><th>Recorded value</th></tr></thead>
<tbody><tr><td>Original amount</td><td>₱300.00</td></tr>
<tr><td>Disbursed Amount</td><td>Not recorded</td></tr></tbody></table>
<h3>Selfies</h3><p><img alt="Selfies" class="evidence-preview"></p>
<p><a href="../assets/image.jpg">Open original</a></p><p>SHA-256 · example</p>
<table id="codes"><thead><tr><th>Archive reference</th><th>Amount (minor units)</th><th>Currency</th></tr></thead>
<tbody><tr><td>A</td><td>1</td><td>PHP</td></tr><tr><td>B</td><td>100000</td><td>PHP</td></tr>
<tr><td>C</td><td>50</td><td>USD</td></tr></tbody></table>
<div class="album"><div class="wide">
<table id="voucher"><thead><tr><th>Cash instruction</th><th>Successful payouts</th></tr></thead>
<tbody><tr><td>₱300.00</td><td>No success recorded</td></tr></tbody></table></div>
<div class="wide"><table id="attempts"><thead><tr><th>Attempted</th><th>Status</th><th>Amount</th></tr></thead>
<tbody>
<tr id="a"><td>31 Jan 2026 · 22:30</td><td>success</td><td>₱1,000.00</td></tr>
<tr id="b" hidden><td>01 Feb 2026 · 01:00</td><td>pending</td><td>Not recorded</td></tr>
<tr id="c"><td>01 Dec 2025 · 10:00</td><td>success</td><td>₱0.00</td></tr>
<tr id="d"><td>01 Dec 2025 · 10:01</td><td>success</td><td>₱20.50</td></tr>
</tbody></table></div></div></article>`;

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({viewport:{width:390,height:840}});
    page.setDefaultTimeout(4000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== 'https://library.example.org') {
        errors.push('External request');
        return route.abort();
      }
      if (url.pathname.startsWith('/static/')) {
        return route.fulfill({body:fs.readFileSync(path.join(__dirname,'..',url.pathname)),
          contentType:url.pathname.endsWith('.css')?'text/css':'text/javascript'});
      }
      const config = url.searchParams.get('widget');
      const meta = config ? `<meta name="ks-presentation" content='${JSON.stringify({layout:"journal", widgets:[config]})}'>` : '';
      return route.fulfill({contentType:'text/html',body:meta + fixture});
    });
    await page.goto('https://library.example.org/view/9101/redemptions/');
    await page.waitForSelector('[data-ks-journal]');
    assert.deepEqual(await page.locator('.ks-finance dd').allTextContents(),
      ['₱300.00','Not recorded','₱300.00','No success recorded']);
    assert.equal(await page.locator('details #voucher').count(),1);
    assert.equal(await page.locator('.ks-evidence details').count(),1);
    assert.equal(await page.locator('.ks-evidence a').getAttribute('href'),'../assets/image.jpg');
    assert.deepEqual(await page.locator('.ks-pesos').allTextContents(),['₱0.01','₱1,000.00']);
    assert.equal(await page.locator('#codes .ks-sort').count(),3);
    assert.equal(await page.locator('#attempts .ks-positive').count(),3);
    assert.equal(await page.locator('#attempts .ks-pending').count(),1);
    const rows = () => page.locator('#attempts tbody tr').evaluateAll(rs=>rs.map(r=>r.id).join(''));
    const amount = page.locator("#attempts th button").last();
    await amount.press('Enter');
    assert.equal(await rows(),'cdab');
    await amount.click();
    assert.equal(await rows(),'adcb');
    assert.equal(await page.locator('#attempts th[aria-sort]').getAttribute('aria-sort'),'descending');
    await amount.click();
    assert.equal(await rows(),'abcd');
    await page.locator('#attempts th button').first().click();
    assert.equal(await rows(),'cdab');
    assert.equal(await page.locator('#b').isVisible(),false);
    for (const widget of ['amounts','sorting','evidence']) {
      await page.goto('https://library.example.org/view/9101/redemptions/?widget='+widget);
      await page.waitForSelector('[data-ks-journal]');
      assert.equal(await page.locator('.ks-zoom').count(),0);
      assert.equal(await page.locator('.ks-sort').count()>0,widget==='sorting');
      assert.equal(await page.locator('.ks-finance').count()>0,widget==='amounts');
      assert.equal(await page.locator('.ks-evidence').count()>0,widget==='evidence');
    }
    const results = await page.evaluate(async () => {
      const {financialSummary, sortableList, statusBadge} = await import('/static/widgets.js');
      const panel = document.createElement('div');
      panel.innerHTML = '<span id="paid"></span><span id="total"></span><span id="span"></span>';
      const list = document.createElement('ol');
      const order = document.createElement('select');
      order.add(new Option('Default', ''));
      order.add(new Option('Highest', 'high'));
      for (const [day, minor] of [['2026-01-01','0'],['2026-01-02','101'],['2026-01-03','99'],['2026-01-04','']]) {
        const row = document.createElement('li');
        Object.assign(row.dataset, {day, minor});
        list.append(row);
      }
      const rows = [...list.children];
      const sort = sortableList(order, rows, {high: row => row.dataset.minor ? -BigInt(row.dataset.minor) : null});
      const read = items => {
        financialSummary(items, panel);
        return [...panel.children].map(el => el.textContent);
      };
      order.value = 'high';
      sort();
      const sorted = [...list.children];
      const rejected = document.createElement('span');
      rejected.textContent = 'Payout rejected';
      statusBadge(rejected);
      return [sorted.map(row => row.dataset.minor), read(sorted), read([rows[0]]), read([]),
        rejected.classList.contains('ks-negative')];
    });
    assert.deepEqual(results, [['101','99','0',''], ['3','₱2.00','2026-01-01 to 2026-01-03'],
      ['1','₱0.00','2026-01-01 to 2026-01-01'], ['0','—','No successful disbursements'], true]);
    const detail = await page.evaluate(async () => {
      const {recordDetail} = await import('/static/record.js');
      const article = document.createElement('article');
      article.innerHTML = `<h1>claim-01</h1>
        <nav class="rx-record-links"><a href="/view/9101/pay-codes/pay-code-02/">Pay Code</a></nav>
        <p><a href="/view/9101/pay-codes/pay-code-02/">pay-code-02</a> ·
        <a href="/view/9101/redeemers/redeemer-01/">0900•••1234</a> · <strong>execution_failed</strong></p>
        <section class="ks-finance"></section>
        <table><thead><tr><th>Detail</th><th>Recorded value</th></tr></thead>
        <tbody><tr><td>Issuer</td><td>account-01</td></tr></tbody></table>
        <h2 id="evidence">Evidence</h2><h2 id="rider-experience">Rider experience</h2>
        <p>Configuration</p><h3>Stamp</h3><p>Unavailable</p><h3>Splash</h3>
        <p><strong>Message</strong></p><p>&lt;example&gt;</p>`;
      document.body.append(article);
      recordDetail(article, {title:'Example',legacy:false,related:[]}, '/view/9101/');
      return [article.querySelector('.kr-event .ks-negative').textContent,
        ...[...article.querySelectorAll('.kr-cards strong')].map(n => n.textContent),
        article.querySelectorAll('.kr-original table').length,article.querySelector('.kr-rider section:last-child').textContent];
    });
    assert.deepEqual(detail,['execution failed','0900•••1234','account-01','pay-code-02','0 images',1,'Message<example>']);
    assert.deepEqual(errors,[]);
    console.log('Journal checks passed');
  } finally { await browser.close(); }
})().catch(e => {console.error(e);process.exitCode=1;});
