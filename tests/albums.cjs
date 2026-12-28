// A disposable library with no real archives, credentials or remote requests.
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const fs = require('node:fs'), path = require('node:path'), os = require('node:os');
const assert = require('node:assert/strict');
const root = fs.mkdtempSync(path.join(os.tmpdir(),'album-test-'));
const fixture = `
import os, socket, asyncio
from pathlib import Path
import uvicorn
root=Path(os.environ["KEEPSAKES_DATA_DIR"])
sock=socket.socket()
sock.bind(("127.0.0.1",0))
port=sock.getsockname()[1]
os.environ.update(APP_PORT=str(port),KEEPSAKES_MODE="local",APP_ENV="test")
import app,timeline,json
from datetime import datetime
class FixedClock(datetime):
    @classmethod
    def now(cls, tz):
        return cls(2026,1,2,tzinfo=tz)
app.datetime=FixedClock
app.viewer_online=lambda port: True
from personal import personal,Edit
catalog = []
for i in (1,2):
    ref=f"item/{i:012x}/"
    folder=root/"site"/ref
    folder.mkdir(parents=True)
    (folder/"index.html").touch()
    catalog.append(f"""[[collection]]
port={9000+i}
index="{i}.json"
title="Collection {i}"
description=""
label="Album"
search="site/search/search_index.json"
timeline={{kind="album",source="sample.json"}}
""")
app.CATALOG.write_text(chr(10).join(catalog))
cards=app.read_catalog(app.CATALOG)
for i,card in enumerate(cards,1):
    (root/"site/thumbs").mkdir(exist_ok=True)
    import base64
    (root/f"site/thumbs/{i:012x}.jpg").write_bytes(base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="))
    timeline.save(root,card,[dict(date=f"202{3+i}-01-0{i}T13:00:00", basis="Camera",
        title=f"Page {i}",path=f"item/{i:012x}/",image=f"thumbs/{i:012x}.jpg",status="")])
    timeline.index_path(root,card).with_suffix(".locations.json").write_text(json.dumps(
        dict(identity=card["identity"], source=card["timeline"], points={f"item/{i:012x}/":[10+i,20]})))
personal(root,cards,Edit(port=9001,path="item/000000000001/",title="Saved one",action="save",favorite=True))
async def run():
    server=uvicorn.Server(uvicorn.Config(app.app, log_level="error"))
    task=asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started and not task.done():
        await asyncio.sleep(.02)
    if server.started:
        print(port,flush=True)
    await task
asyncio.run(run())
`;
async function check(browser,base,width) {
  const page=await browser.newPage({viewport:{width,height:840}});
  page.setDefaultTimeout(4000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort());
  await page.route(base+'/view/9001/thumbs/000000000001.jpg',route=>route.fulfill({
    path:path.join(root,'site/thumbs/000000000001.jpg'),contentType:'image/gif'}));
  await page.route(base+'/view/9001/previews/000000000001.jpg',route=>route.fulfill({status:404}));
  await page.route(base+'/view/9002/thumbs/000000000002.jpg',route=>route.fulfill({
    path:path.join(root,'site/thumbs/000000000002.jpg'),contentType:'image/gif'}));
  await page.route(base+'/view/9002/previews/000000000002.jpg',route=>width===320
    ?route.fulfill({status:404})
    :route.fulfill({path:path.join(root,'site/thumbs/000000000002.jpg'),contentType:'image/gif'}));
  const click=name=>page.getByRole('button',{name,exact:true}).click();
  const dialog=page.locator('dialog');
  // More than one page of matches, with no writes to the generated records.
  await page.route(base+'/timeline',async route=>{
    const response=await route.fetch();
    const events=Array.from({length:101},(_,i)=>({
      port:9001, url:'/view/9001/item/'+i+'/', date:(i<100?'2025':'2024')+'-01-01T10:00:00',
      title:'Sample '+i, basis:'Camera', collection:'Test'
    }));
    const body=(await response.text()).replace(/(<script type="application\/json" id="events">)[^<]*/,
      (_,start)=>start+JSON.stringify(events));
    await route.fulfill({response,body});
  },{times:1});
  await page.goto(base+'/timeline');
  await click('Select records');
  await page.locator('.ks-pick').first().click();
  await click('Select all matching records');
  await page.getByText('Selection unchanged (1).',{exact:false}).waitFor();
  await page.locator('#year').selectOption('2025');
  await click('Select all matching records');
  assert.equal(await page.locator('.moment-card').count(),36);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  await click('Review selection');
  assert.equal(await dialog.locator('li').count(),100);
  await dialog.getByText('100 selected · 0 hidden by filters').waitFor();
  assert.equal(await dialog.locator('.ks-preview').first().textContent(),'No preview');
  assert.equal(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1),true);
  await dialog.getByRole('button',{name:'Cancel'}).click();
  await click('Clear tray');
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('ks-selection')),null);
  await page.evaluate(()=>sessionStorage.setItem('ks-selection',JSON.stringify({
    scope:'expired',pages:[{port:9001,path:'item/000000000001/',title:'Expired'}]
  })));
  await page.goto(base+'/timeline');
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('ks-selection')),null);
  const personalization = page.locator('#personalization:enabled');
  const moments = page.locator('.moment-card');
  await personalization.selectOption('favorite');
  assert.equal(await moments.count(),1);
  assert.match(await moments.innerText(),/Page 1/);
  await page.locator('#year').selectOption('2025');
  assert.equal(await moments.count(),0);
  await personalization.selectOption('unorganized');
  assert.match(await moments.innerText(),/Page 2/);
  await personalization.selectOption('noted');
  assert.equal(await moments.count(),0);
  await click('Clear filters');
  assert.equal(await moments.count(),2);
  assert.equal(await personalization.inputValue(),'');
  await click('Select records');
  await personalization.selectOption('favorite');
  await click('Select all matching records');
  assert.equal(await page.locator('.ks-pick[aria-pressed=true]').count(),1);
  await personalization.selectOption('');
  await click('Select all matching records');
  await click('Select all matching records');
  assert.equal(await page.locator('.ks-pick[aria-pressed=true]').count(),2);
  await page.goto(base+'/');
  await page.reload();
  await click('Review selection');
  await dialog.getByText('2 selected · 0 hidden by filters · 2 from other views').waitFor();
  assert.equal(await dialog.locator('li').count(),2);
  const reviewRows=page.locator('.ks-review li');
  await reviewRows.first().locator('.ks-preview button').click();
  await page.locator('.ks-enlarge img').waitFor();
  await page.keyboard.press('Escape');
  await page.locator('.ks-enlarge').waitFor({state:'detached'});
  await reviewRows.first().locator('.ks-cover').click();
  await reviewRows.first().locator('.ks-down').press('Enter');
  assert.match(await reviewRows.last().innerText(),/Page 1/);
  if (width>500) {
    await reviewRows.last().locator('.ks-grip').dragTo(reviewRows.first());
    assert.match(await reviewRows.first().innerText(),/Page 1/);
    await reviewRows.first().locator('.ks-grip').dragTo(reviewRows.last());
  }
  assert.equal(await reviewRows.last().locator('.ks-cover').getAttribute('aria-pressed'),'true');
  await dialog.getByRole('button',{name:'Cancel'}).click();
  await page.goto(base+'/saved');
  await click('Review selection');
  assert.equal(await dialog.getByLabel('Bulk action').inputValue(),'album');
  await dialog.getByLabel('New album name').fill('Mixed tray');
  await click('Apply to selection');
  await page.getByText('2 of 2 updated.',{exact:false}).waitFor();
  await page.goto(base+'/albums');
  await page.getByText('Mixed tray',{exact:true}).waitFor();
  assert.match(await page.locator('#album-grid img').getAttribute('src'),/9001\/thumbs/);
  await page.getByText('Mixed tray',{exact:true}).click();
  await page.locator('#album-grid section').nth(1).waitFor();
  assert.deepEqual(await page.locator('#album-grid small').allTextContents(),['Collection 2','Collection 1']);
  const cards = page.locator('#album-grid section');
  await cards.last().getByText('Album cover').waitFor();
  await cards.first().getByText('Set cover',{exact:true}).click();
  await cards.first().getByText('Album cover').waitFor();
  if (width>500) {
    await cards.first().locator('.ks-album-grip').dragTo(cards.last());
    await cards.last().getByText('Album cover').waitFor();
    assert.deepEqual(await page.locator('#album-grid small').allTextContents(),['Collection 1','Collection 2']);
  }
  await click('Use automatic cover');
  await page.getByRole('button',{name:'Set cover',exact:true}).nth(1).waitFor();
  assert.equal(await page.locator('.ks-cover-label').count(),0);
  await click('Slideshow');
  const caption = page.locator('.ks-playback span');
  await caption.waitFor();
  assert.match(await caption.innerText(),/^1 \/ 2/);
  await click('Pause');
  await page.keyboard.press('ArrowRight');
  await caption.filter({hasText:'2 / 2'}).waitFor();
  await click('Play');
  await caption.filter({hasText:'1 / 2'}).waitFor({timeout:8000});
  await page.locator('.pswp__button--close').click();
  await page.locator('.pswp').waitFor({state:'detached'});
  await click('Delete album');
  await dialog.getByRole('button',{name:'Delete album'}).click();
  await page.getByRole('button',{name:'New album'}).waitFor();
  await page.goto(base+'/timeline');
  await click('Select records');
  await click('Select all matching records');
  await personalization.selectOption('favorite');
  await click('Review selection');
  assert.equal(await dialog.locator('li').count(),2);
  await dialog.getByLabel('Bulk action').selectOption('album');
  await dialog.getByLabel('New album name').fill('Selection test');
  await dialog.getByText('2 selected · 1 hidden by filters').waitFor();
  assert.equal(await dialog.locator('li img').count(),2);
  const filtered = dialog.locator('li:has(.ks-filtered:visible)');
  assert.match(await filtered.innerText(),/Page 2/);
  await filtered.locator('.ks-remove').click();
  await dialog.getByText('1 selected · 0 hidden by filters').waitFor();
  assert.equal(await dialog.getByLabel('New album name').inputValue(),'Selection test');
  await click('Apply to selection');
  await page.getByText('1 of 1 updated.',{exact:false}).waitFor();
  await personalization.selectOption('album');
  assert.equal(await moments.count(),1);
  assert.match(await moments.innerText(),/Page 1/);
  await click('Select records');
  await click('Select all matching records');
  await click('Review selection');
  await dialog.locator('li .ks-remove').click();
  await dialog.waitFor({state:'detached'});
  assert.equal(await page.getByRole('button',{name:'Review selection'}).isDisabled(),true);
  await page.goto(base+'/albums');
  await page.getByText('Selection test',{exact:true}).click();
  await click('Delete album');
  await dialog.getByRole('button',{name:'Delete album'}).click();
  await page.locator('dialog').waitFor({state:'detached'});
  await page.goto(base+'/');
  const daily = page.locator('#anniversary');
  const shelves=page.getByRole('navigation',{name:'Personal library'});
  assert.deepEqual(await shelves.locator('a').evaluateAll(nodes=>nodes.map(a=>a.pathname)),
    ['/people','/places','/albums','/stories']);
  await page.getByRole('heading',{name:'Your library'}).waitFor();
  await daily.getByText('Page 2',{exact:true}).waitFor();
  assert.equal(await daily.locator('.day-item').count(),1);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  await page.getByRole('searchbox').fill('test');
  await daily.waitFor({state:'hidden'});
  assert.equal(await shelves.isVisible(),false);
  await page.getByRole('searchbox').fill('');
  await daily.waitFor();
  await shelves.waitFor();
  await daily.getByText('Memory Calendar →').click();
  await page.locator('#selected').getByText('Page 2',{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  await page.locator('.dates .occupied').first().click();
  await page.locator('#selected').getByText('Page 1',{exact:true}).waitFor();
  await page.locator('.months a').nth(1).click();
  assert.equal(await page.locator('.dates a').count(),29);
  await page.getByText('No dated memories found for this day.').waitFor();
  const outside=[];
  const track=request=>{if(new URL(request.url()).origin!==base) outside.push(request.url());};
  page.on('request',track);
  const geography=page.waitForResponse(response=>response.url()===base+'/static/geography.json');
  await page.goto(base+'/map');
  assert.equal((await geography).status(),200);
  const map=page.locator('#atlas');
  await map.scrollIntoViewIfNeeded();
  const box=await map.boundingBox();
  await map.click({position:{x:box.width/2,y:42}});
  await page.locator('#map-status').getByText(/1 of 2/).waitFor();
  assert.equal(await page.locator('.atlas section:visible').count(),1);
  await click('Zoom in');
  await click('Zoom out');
  await page.getByRole('combobox').selectOption('0');
  await page.locator('.atlas section:visible').getByText('Page 1',{exact:true}).waitFor();
  await click('Show all');
  assert.equal(await page.locator('.atlas section:visible').count(),2);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  assert.deepEqual(outside,[]);
  await page.getByRole('button',{name:'Name this location'}).last().click();
  await dialog.getByLabel('Place name').fill('Garden');
  await dialog.getByLabel('Personal recollections').fill('Sunday <walk>');
  await click('Create place');
  await dialog.locator('a').click();
  await page.getByText('GPS match · Collection 2').waitFor();
  await page.getByText('Sunday <walk>').waitFor();
  await page.getByText('Show on map').click();
  await page.locator('.atlas section:visible').getByText('Garden →').waitFor();
  assert.equal(await page.locator('.atlas section:visible').count(),1);
  await page.goto(base+'/saved');
  await page.locator('#ks-results .ks-place-btn').click();
  await click('Garden');
  await dialog.locator('a').click();
  await page.getByText('Manual link · Collection 1').waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  await click('Edit place');
  await dialog.getByLabel('Place name').fill('Public garden');
  await click('Save place');
  await page.getByRole('heading',{name:'Public garden'}).waitFor();
  await click('Disconnect map');
  await click('Disconnect');
  await dialog.waitFor({state:'hidden'});
  await page.getByText('Manual link · Collection 1').waitFor();
  assert.equal(await page.locator('#album-grid section').count(),1);
  await click('Unlink');
  await click('Remove link');
  await page.getByText('Choose + Place',{exact:false}).waitFor();
  await page.goto(base+'/timeline');
  await page.locator('.moment-card .ks-story-btn').first().click();
  await dialog.getByLabel('Story title').fill('A Sunday walk');
  await dialog.getByLabel('Recollection').fill('A <quiet> morning');
  await dialog.getByRole('combobox',{name:'Place',exact:true}).selectOption({label:'Public garden'});
  await click('Save entry');
  await dialog.locator('a').click();
  await page.getByText('A <quiet> morning',{exact:true}).waitFor();
  await page.getByRole('heading',{name:'January 2, 2025'}).waitFor();
  await page.locator('#story-pages img').evaluate(image=>image.decode());
  await page.locator('#story-pages img').waitFor();
  await click('Write entry');
  await dialog.getByLabel('Recollection').fill('The first walk');
  await dialog.getByLabel('Date (optional)').fill('2023-01-01');
  await click('Save entry');
  await page.getByText('The first walk').waitFor();
  assert.equal(await page.locator('#story-pages p').first().textContent(),'The first walk');
  await page.getByRole('button',{name:'Edit entry'}).first().click();
  await dialog.getByLabel('Recollection').fill('Our first walk');
  await click('Save entry');
  await page.getByText('Our first walk').waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  await page.getByText('Read Storybook').click();
  await page.getByText('Chapter 1 of 2 · 2023').waitFor();
  assert.equal(await page.locator('header').isVisible(),false);
  assert.equal(await page.locator('.book-chapter:visible').count(),1);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  await click('Next');
  await page.getByText('Chapter 2 of 2 · 2025').waitFor();
  const bookImage=page.locator('.book-entry img');
  await bookImage.scrollIntoViewIfNeeded();
  await bookImage.evaluate(image=>image.readyForPrint);
  assert.match(await bookImage.getAttribute('src'),width===320?/thumbs/:/previews/);
  await click('Previous');
  await page.getByRole('combobox',{name:'Chapter'}).selectOption('1');
  await page.evaluate(()=>{window.print=()=>{window.didPrint=true;};});
  await click('Print story');
  await page.waitForFunction(()=>window.didPrint);
  await page.emulateMedia({media:'print'});
  assert.equal(await page.locator('.book-chapter:visible').count(),2);
  assert.equal(await page.locator('#album-tools').isVisible(),false);
  const pdf=await page.pdf({format:'A4'});
  assert.ok(pdf.length>1000);
  const extract=require('node:child_process').spawnSync('pdftotext',['-','-'],{input:pdf,encoding:'utf8'});
  if (!extract.error) {
    assert.equal(extract.status,0);
    assert.match(extract.stdout,/Our first walk/);
    assert.match(extract.stdout,/A <quiet> morning/);
    assert.doesNotMatch(extract.stdout,/Back to editor|Print story|Edit entry/);
  }
  await page.emulateMedia({media:'screen'});
  await page.getByText('← Back to editor').click();
  await page.getByText('Read Storybook').waitFor();
  await page.getByRole('button',{name:'Remove',exact:true}).first().click();
  await click('Remove entry');
  await dialog.waitFor({state:'hidden'});
  await page.locator('#story-pages a').getByText('Public garden').click();
  await click('Delete place');
  await click('Confirm deletion');
  await page.getByRole('button',{name:'New place'}).waitFor();
  await page.goto(base+'/stories');
  await page.getByText('A Sunday walk').click();
  await page.getByText('Place unavailable').waitFor();
  await click('Delete story');
  await click('Confirm deletion');
  await page.getByRole('button',{name:'New story'}).waitFor();
  assert.deepEqual(outside,[]);
  page.off('request',track);
  await page.goto(base+'/timeline');
  await page.locator('.moment-card button').first().click();
  await dialog.locator('input').fill('Travel');
  await click('Create and add');
  await click('Done');
  await page.goto(base+'/saved');
  await page.locator('#ks-results .ks-album-btn').click();
  await click('Travel · 1');
  await dialog.locator('a').click();
  await page.locator('#album-grid section').nth(1).waitFor();
  assert.equal(await page.locator('#album-grid small').first().textContent(),'Collection 2');
  await page.locator('#album-grid .ks-person-btn').first().click();
  await dialog.getByLabel('Name',{exact:true}).fill('Alex');
  await dialog.getByLabel('Distinguishing label (optional)').fill('College');
  await dialog.locator('select').selectOption('Pictured');
  await dialog.locator('textarea').fill('On the left');
  await click('Create and link');
  await click('Done');
  await page.getByRole('button',{name:'Later',exact:true}).first().click();
  await page.locator('#album-grid section:first-child small').filter({hasText:'Collection 1'}).waitFor();
  await click('Rename');
  await dialog.locator('input').fill('Trip');
  await dialog.getByRole('button',{name:'Rename'}).click();
  await page.locator('h1').filter({hasText:'Trip'}).waitFor();
  await page.reload();
  await page.locator('#album-grid section').nth(1).waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  await page.getByRole('button',{name:'Remove'}).first().click();
  await dialog.getByRole('button',{name:'Remove'}).click();
  await page.getByText('1 page',{exact:true}).waitFor();
  await click('Delete album');
  await dialog.getByRole('button',{name:'Delete album'}).click();
  await page.getByRole('button',{name:'New album'}).waitFor();
  assert.equal(await page.locator('#album-grid section').count(),0);
  await page.goto(base+'/saved');
  await page.locator('#ks-results .ks-person-btn').click();
  await dialog.getByLabel('Find a person').fill('College');
  await click('Alex · College');
  await dialog.locator('select').selectOption('Redeemer');
  await click('Link page');
  await dialog.locator('a').click();
  await page.locator('#people-grid section').nth(1).waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  assert.equal(await page.locator('#people-grid small').first().textContent(),'Collection 1 · Redeemer');
  await click('Edit biography');
  await dialog.getByLabel('Relationship').fill('Friend');
  await dialog.getByLabel('Birthday').fill('2000-02-29');
  await dialog.getByLabel('Personal recollections').fill('At the park <b>together</b>');
  await click('Save biography');
  await page.getByText('Birthday · February 29, 2000').waitFor();
  await page.getByRole('button',{name:'Use as profile photo'}).first().click();
  await page.locator('.profile-bio img').waitFor();
  await page.getByText('At the park <b>together</b>').waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  await page.getByText('← All people').click();
  await page.locator('#people-grid a img').click();
  await click('Clear profile photo');
  await page.locator('.profile-bio img').waitFor({state:'detached'});
  await page.getByRole('button',{name:'Use as profile photo'}).first().click();
  await page.locator('.profile-bio img').waitFor();
  const months = page.locator('.person-month');
  assert.deepEqual(await months.allTextContents(),['January 2024','January 2025']);
  await page.getByRole('combobox',{name:'Order',exact:true}).selectOption('desc');
  assert.deepEqual(await months.allTextContents(),['January 2025','January 2024']);
  await page.getByRole('combobox',{name:'Year',exact:true}).selectOption('2024');
  assert.equal(await page.locator('#people-grid section').count(),1);
  await page.getByRole('combobox',{name:'Year',exact:true}).selectOption('');
  await page.getByRole('combobox',{name:'Order',exact:true}).selectOption('asc');
  await page.route('**/people',async route=>{
    if (route.request().method() !== 'POST') return route.continue();
    const response=await route.fetch();
    const json=await response.json();
    Object.assign(json.links.find(item=>item.role==='Pictured'),{date:'',basis:'Undated'});
    await route.fulfill({response,json});
  });
  await page.reload();
  await page.getByRole('heading',{name:'Undated'}).waitFor();
  await page.unroute('**/people');
  assert.deepEqual(await months.allTextContents(),['January 2024','Undated']);
  await page.getByText('On the left',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Edit link'}).first().click();
  await dialog.locator('select').selectOption('Issuer');
  await click('Save link');
  await page.getByText('Collection 1 · Issuer',{exact:true}).waitFor();
  await page.goto(base+'/timeline');
  await page.locator('.moment-card .ks-person-btn').first().click();
  await dialog.getByText('Alex · College · Pictured ✓').click();
  await click('Edit person');
  await dialog.getByLabel('Name',{exact:true}).fill('Alex Smith');
  await click('Save person');
  await page.getByRole('heading',{name:'Alex Smith'}).waitFor();
  await page.getByRole('button',{name:'Unlink'}).first().click();
  await click('Remove link');
  await page.getByText('College · 1 linked page').waitFor();
  assert.equal(await page.locator('.profile-bio img').count(),0);
  await page.getByText('Birthday · February 29, 2000').waitFor();
  await click('Delete person');
  await click('Delete profile');
  await page.getByRole('button',{name:'New person'}).waitFor();
  assert.equal(await page.locator('#people-grid > a').count(),0);
  assert.deepEqual(errors,[]);
  await page.close();
  console.log('Album and People checks passed',width);
}
(async()=>{
  const server=spawn('.venv/bin/python',['-c',fixture],{env:{...process.env,KEEPSAKES_DATA_DIR:root,
    KEEPSAKES_CATALOG:path.join(root,'library.toml')},stdio:['ignore','pipe','inherit']});
  let browser;
  try {
    const [port]=await once(server.stdout,'data');
    browser=await chromium.launch();
    if (process.argv.includes('--manual')) await illustrate(browser,'http://127.0.0.1:'+String(port).trim());
    else for (const width of [1280,320]) await check(browser,'http://127.0.0.1:'+String(port).trim(),width);
  } finally {
    if (browser) await browser.close();
    server.kill();
    if (server.exitCode===null) await once(server,'exit');
    fs.rmSync(root,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1;});

// Optional manual illustrations use only the temporary library above.
async function illustrate(browser,base) {
  const page = await browser.newPage({viewport:{width:1200,height:940}});
  page.setDefaultTimeout(5000);
  await page.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort());
  for (const i of [1,2]) {
    await page.route(base+'/view/900'+i+'/thumbs/00000000000'+i+'.jpg',route=>route.fulfill({
      path:path.resolve('static',i===1?'lake.svg':'covers.svg'),contentType:'image/svg+xml'}));
  }
  const shot = async (name,selector) => {
    await page.evaluate(()=>document.fonts.ready);
    await page.locator(selector).screenshot({path:'docs/assets/'+name+'.png',animations:'disabled'});
  };
  const click = name=>page.getByRole('button',{name,exact:true}).click();
  await page.goto(base+'/');
  await shot('library','.top');
  await page.goto(base+'/saved');
  await page.locator('#ks-results .ks-album-btn').waitFor();
  await shot('saved','main');
  await page.goto(base+'/timeline');
  await page.locator('#personalization:enabled').waitFor();
  await shot('timeline','.time-controls');
  await click('Select records');
  await click('Select all matching records');
  await click('Review selection');
  await page.locator('.ks-cover').first().click();
  await page.getByLabel('New album name').fill('Weekend walks');
  await shot('tray','.ks-review');
  await click('Apply to selection');
  await page.getByText('2 of 2 updated.',{exact:false}).waitFor();
  await page.goto(base+'/albums');
  await page.getByText('Weekend walks',{exact:true}).click();
  await page.locator('#album-grid section').nth(1).waitFor();
  await shot('album','main');
  await page.close();
}
