const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const base=process.argv[2];
(async()=>{
  const browser=await chromium.launch();
  try {
    for (const width of [1280, 375]) {
      const page=await browser.newPage({viewport:{width,height:810}});
      page.setDefaultTimeout(4000);
      const errors=[];
      page.on('response',r=>{if(r.status()>=400) errors.push(r.url());});
      await page.route('**/*',r=>{
        if (new URL(r.request().url()).origin===base) return r.continue();
        errors.push(r.request().url());
        return r.abort();
      });
      page.on('pageerror',error=>errors.push(error.message));
      await page.goto(base+'/');
      if(width===1280) {
        const query=page.locator('[data-md-component="search-query"]'); await query.click(); await query.pressSequentially('claim-000001',{delay:45});
        for(const name of ['primary','commercial']) {
          await page.locator('.md-search-result a[href*="'+name+'/redemptions/claim-000001/"]').first().waitFor({state:'attached'});
        }
      }
      for (const [source,code] of [['primary','000001'],['commercial','100001'],['commercial','200001']]) {
        await page.goto(base+'/');
        await page.locator('article a[href="'+source+'/"]').first().click();
        assert.equal(new URL(page.url()).pathname,'/'+source+'/');
        await page.goto(base+'/'+source+'/redemptions/');
        await page.locator('#filters input').first().waitFor();
        const claim=code==='200001'?'claim-000002':'claim-000001';
        await page.locator('article a').filter({hasText:claim}).first().click();
        assert.equal(new URL(page.url()).pathname,'/'+source+'/redemptions/'+claim+'/');
        const article=page.locator('article');
        assert.ok((await article.innerText()).includes('pay-code-'+code));
        assert.ok((await article.locator('h1').innerText()).toLowerCase().startsWith(source));
        if(source==='commercial') assert.ok((await article.innerText()).includes('Commercial group '+(code==='200001'?'B':'A')));
        const imgs=article.locator('img');
        assert.ok(await imgs.count());
        await imgs.evaluateAll(images=>Promise.all(images.map(i=>i.decode())));
        await page.goto(base+'/'+source+'/redeemers/redeemer-000001/');
        assert.ok((await page.locator('article').innerText()).includes('pay-code-'+code));
        await page.goto(base+'/'+source+'/integrity/');
        await page.locator('article h1').waitFor();
      }
      assert.deepEqual(errors,[]);
      await page.close();
      console.log('Paired site passed',width);
    }
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
