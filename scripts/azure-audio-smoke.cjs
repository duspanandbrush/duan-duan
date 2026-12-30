const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 const page=await browser.newPage({viewport:{width:390,height:844}});const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{localStorage.setItem('lazycow_handbook_beta_v1',JSON.stringify({done:{'1.2:0':true},mistakes:{'1.2:0':true}}));localStorage.setItem('woxing_courses_v2',JSON.stringify({'values-03':{completed:true}}));});
 await page.goto('file://'+path.resolve(process.argv[2]||'index.html'));
 assert.equal(await page.locator('.handbook-tile').count(),26);
 await page.locator('[data-handbook-id="4.7"]').click();
 assert.match(await page.locator('#learning audio').first().getAttribute('src'),/topic-4-7\.mp3$/);
 assert.equal(await page.locator('#learning audio').first().evaluate(a=>a.loop),false);
 await page.locator('#learning audio').first().evaluate(a=>a.load());
 await page.waitForFunction(()=>document.querySelector('#learning audio').readyState>=1);
 await page.getByRole('button',{name:/跑步冠军/}).click();
 assert.match(await page.locator('#learning audio').first().getAttribute('src'),/lesson-sport-04\.mp3$/);
 assert.equal(await page.locator('#learning .learn-block').count(),3);
 await page.locator('#learning audio').first().evaluate(a=>{a.load()});
 await page.waitForFunction(()=>document.querySelector('#learning audio').readyState>=1);
 assert.equal(await page.locator('#learning audio').first().evaluate(a=>a.duration>2),true);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('woxing_courses_v2'))['values-03'].completed),true);
 assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('lazycow_handbook_beta_v1')).mistakes['1.2:0']),true);
 await page.getByRole('button',{name:'开始理解练习 · Check understanding'}).click();
 assert.ok(await page.locator('#learning .choice').count()>=3);
 assert.deepEqual(errors,[]);
 await browser.close();console.log('PASS mobile topic audio, lesson audio metadata, audio load, written facts, quiz and existing progress.');
})().catch(e=>{console.error(e);process.exit(1)})
