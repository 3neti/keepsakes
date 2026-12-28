// Run with Node and Playwright on the module path. All requests are intercepted.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const base = 'https://library.example.org';
const fixture = `<link rel="stylesheet" href="/static/photoswipe/photoswipe.css">
<link rel="stylesheet" href="/static/gallery.css">
<script type="module" src="/static/gallery.js"></script>
<article>
<a class="tile photos" href="../item/aaaaaaaaaaaa/"><img src="thumb.jpg"><span>Detail</span></a>
<a class="tile videos" href="../item/bbbbbbbbbbbb/"><img src="thumb.jpg"></a>
<li><a href="../pay-codes/a/">Pay Code</a><p><img class="evidence-preview" src="thumb.jpg"></p>
<p><a href="../assets/original.png">Open original</a></p></li>
<figure><a href="../images/photo.jpg"><img src="thumb.jpg"></a><a href="../vouchers/1/">Voucher</a></figure>
<figure><a href="../images/photo.jpg"><img src="thumb.jpg"></a><a href="../vouchers/2/">Voucher</a></figure>
<figure><a href="https://other.example.org/out.jpg"><img src="thumb.jpg"></a></figure>
</article>`;
async function check(browser, width) {
  const page = await browser.newPage({viewport:{width, height:800}});
  page.setDefaultTimeout(4000);
  const full = [], errors = [];
  const photos = Array.from({length: 16}, (_, i) =>
    '<a class="tile photos" href="../item/' + String(i).padStart(12, '0') +
    '/"><img src="' + i + 'thumb.jpg"><span>Date</span><small>Title</small></a>').join('');
  const album = fixture.split('<article>')[0] + '<article class="md-typeset"><div class="album">' + photos + '</div></article>';
  page.on('pageerror', e => errors.push(e.message));
  const calls = [];
  await page.route('**/*', route => {
    if (route.request().url() === base + '/personal') {
      const data = route.request().postDataJSON();
      if (data.action === 'badges') {
        const rows = [{port:9001,path:'pay-codes/a/',favorite:true,album:true},
          {port:9001,path:'pay-codes/b/',favorite:true,story:true}];
        if (calls.some(c => c.action === 'save')) rows.push({port:9002,path:'item/c/',favorite:true});
        return route.fulfill({json:rows});
      }
      calls.push(data);
      return route.fulfill({json:{favorite:false,note:'',tags:[],version:'',...data}});
    }
    const url = new URL(route.request().url());
    if (url.origin !== base) {
      errors.push('Unexpected external request');
      return route.abort();
    }
    if (url.pathname.startsWith('/static/')) {
      return route.fulfill({body:fs.readFileSync(path.join(__dirname, '..', url.pathname)),
        contentType:url.pathname.endsWith('.css')?'text/css':'text/javascript'});
    }
    if (route.request().resourceType() === 'image') {
      if (url.pathname.endsWith('/missing.png')) return route.fulfill({status:404});
      const thumb = url.pathname.endsWith('thumb.jpg');
      if (!thumb) full.push(url.pathname);
      const size = thumb ? (url.pathname.endsWith('1thumb.jpg') ? 'width="50" height="100"' : 'width="80" height="50"') : 'width="1200" height="1800"';
      return route.fulfill({contentType:'image/svg+xml',body:`<svg xmlns="http://www.w3.org/2000/svg" ${size}><rect width="100%" height="100%" fill="blue"/></svg>`});
    }
    if (url.pathname === '/timeline') return route.fulfill({contentType:'text/html',body:`
      <link rel="stylesheet" href="/static/photoswipe/photoswipe.css">
      <script type="module" src="/static/media.js"></script>
      <meta charset="utf-8"><script defer src="/static/personal.js"></script>
      <main>
      <article data-kind="Stamp"><button data-organize>Organize</button>
        <div class="usage"><a href="/view/9001/pay-codes/a/#stamp">A</a></div>
        <div class="usage"><a href="/view/9001/pay-codes/a/index.html">A</a></div>
        <div class="usage" hidden><a href="/view/9001/pay-codes/b/">B</a></div>
        <div class="usage"><a href="/view/9002/pay-codes/c/#stamp">C</a></div>
      </article>
      <a href="/view/9001/item/a/" data-media="/view/9001/large.jpg"><img src="/view/9001/thumb.jpg">First</a>
      <a hidden href="/view/9001/item/b/" data-media="/view/9001/hidden.jpg"><img src="/view/9001/thumb.jpg">Hidden</a>
      <a href="/view/9002/item/c/" data-media="/view/9002/missing.png"><img src="/view/9002/thumb.jpg">Last</a>
      </main>`});
    if (url.searchParams.has('compact')) {
      const display = {layout:'album',density:'compact',widgets:[],sections:{Photographs:'album'}};
      const config = `<meta name="ks-presentation" content='${JSON.stringify(display)}'>
        <script defer src="/static/personal.js"></script>`;
      return route.fulfill({contentType:'text/html',body:config+album});
    }
    return route.fulfill({contentType:'text/html',body:url.pathname.endsWith('/album/') ? album : fixture});
  });
  await page.goto(base+'/view/9101/photos/');
  assert.equal(await page.locator('.ks-zoom').count(),4);
  assert.equal(full.length,0);
  await page.locator('.photos img').click();
  const action = page.locator('.pswp__archive a');
  await action.waitFor();
  assert.equal(await action.textContent(),'View item');
  await page.locator('.pswp__button--zoom:visible').click();
  assert.deepEqual(full,['/view/9101/previews/aaaaaaaaaaaa.jpg']);
  for (const next of ['pay-codes/a/', 'vouchers/1/', 'vouchers/2/']) {
    await page.keyboard.press('ArrowRight');
    await page.waitForFunction(next => document.querySelector('.pswp__archive a').href.endsWith(next), next);
    await page.waitForFunction(() => document.querySelector('.pswp__item[aria-hidden="false"] img:not(.pswp__img--placeholder)')?.naturalWidth === 1200);
  }
  await page.keyboard.press('Escape');
  await page.locator('.pswp').waitFor({state:'detached'});
  assert.equal(await page.locator('.photos:focus').count(),1);
  await page.locator('.evidence-preview').press('Enter');
  await action.waitFor();
  assert.equal(await action.textContent(),'View Pay Code');
  await page.locator('.pswp__button--close').click();
  await page.locator('.photos span').click();
  assert.ok(page.url().endsWith('/item/aaaaaaaaaaaa/'));
  await page.goto(base+'/view/9101/album/');
  await page.locator('.ks-album').waitFor();
  const geometry = () => page.locator('.ks-album').evaluate(group => {
    const bounds = group.getBoundingClientRect();
    const cards = [...group.children].map(card => card.getBoundingClientRect());
    return {
      height: bounds.height,
      inside: cards.every(card => card.bottom <= bounds.bottom + 1 && card.right <= bounds.right + 1),
      separate: cards.every((card,i) => !i || card.left >= cards[i-1].right-1 || card.top >= cards[i-1].bottom-1),
      fit: [...group.querySelectorAll('img')].every(img => getComputedStyle(img).objectFit === 'contain')
    };
  });
  const initial = await geometry();
  assert.ok(initial.inside && initial.separate && initial.fit);
  await page.getByRole('button',{name:'Compact'}).click();
  const dense = await geometry();
  assert.ok(dense.inside && dense.separate && dense.height < initial.height);
  await page.locator('.ks-zoom').first().click();
  await action.waitFor();
  assert.equal(await action.textContent(), 'View item');
  await page.keyboard.press('Escape');
  await page.locator('.pswp').waitFor({state:'detached'});
  await page.goto(base+'/view/9101/album/?compact=1');
  await page.locator('.ks-album').waitFor();
  assert.equal(await page.getByRole('button',{name:'Compact'}).getAttribute('aria-pressed'),'true');
  assert.equal(await page.locator('.ks-zoom, #ks-tools button, #ks-tools a[href="/saved"]').count(),0);
  await page.locator('.ks-sections summary').click();
  const section = page.locator('.ks-sections a[aria-current]');
  assert.equal(await section.getAttribute('href'),'/view/9101/album/');
  await section.press('Escape');
  assert.equal(await section.isVisible(),false);
  await page.locator('.photos img').first().click();
  assert.ok(page.url().endsWith('/item/000000000000/'));
  await page.goto(base+'/timeline');
  const first = page.locator('main a[data-media]').first();
  await first.press('Space');
  await action.waitFor();
  assert.ok((await action.getAttribute('href')).endsWith('/item/a/'));
  await page.keyboard.press('ArrowRight');
  await page.waitForFunction(() => document.querySelector('.pswp__archive span').textContent.includes('Thumbnail only'));
  assert.ok((await action.getAttribute('href')).endsWith('/item/c/'));
  assert.ok(!full.some(path => path.endsWith('hidden.jpg')));
  assert.equal(calls.length,0);
  assert.deepEqual(await page.locator('.ks-marks span').allTextContents(),['★ Favorite 1/2','Album 1/2']);
  await page.locator('.pswp__archive button').click();
  await page.locator('.ks-organize [aria-pressed=false]').click();
  await page.locator('.ks-organize [aria-pressed=true]').waitFor();
  assert.deepEqual(calls.map(c => [c.action,c.port,c.path]),
    [['read',9002,'item/c/'],['save',9002,'item/c/']]);
  await page.keyboard.press('Escape');
  await action.waitFor();
  await page.locator('.pswp__archive button[title="★ Favorite"]').waitFor();
  assert.ok((await action.getAttribute('href')).endsWith('/item/c/'));
  await page.keyboard.press('Escape');
  await page.locator('.pswp').waitFor({state:'detached'});
  assert.equal(await first.evaluate(link => link === document.activeElement),true);
  await page.locator('[data-organize]').click();
  assert.equal(await page.locator('.ks-organize option').count(),3);
  assert.match(await page.locator('.ks-organize option').nth(1).textContent(),/★ Favorite · Album/);
  assert.equal(calls.length,2);
  await page.locator('.ks-organize select').selectOption('1');
  await page.locator('.ks-organize [aria-pressed]').waitFor();
  assert.deepEqual(calls.at(-1),{action:'read',port:9002,path:'pay-codes/c/'});
  await page.keyboard.press('Escape');
  await first.press('Enter');
  assert.ok(page.url().endsWith('/item/a/'));
  assert.deepEqual(errors,[]);
  await page.close();
  console.log('Gallery checks passed',width);
}
(async () => {
  const browser = await chromium.launch();
  try { for (const width of [1280,390]) await check(browser,width); }
  finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
