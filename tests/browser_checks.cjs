// Browser interaction checks use simulated answers, never live Gemini quota.
const {chromium} = require('playwright');
const fs = require('fs');
const path = require('path');
const assert = require('assert/strict');
(async () => {
  const output = path.resolve('output/browser');
  fs.mkdirSync(output, {recursive:true});
  const browser = await chromium.launch({...(process.env.PAWCONNECT_TEST_BROWSER === 'chromium' ? {} : {channel:'msedge'}), headless:true});
  const checks = [];
  try {
    for (const width of [1366, 390]) {
      const context = await browser.newContext({viewport:{width, height:900}});
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      let submissions = 0;
      let saved = [];
      await page.route('**/api/history', route => route.fulfill({json:{messages:saved}}));
      await page.route('**/api/reset', route => {saved=[]; return route.fulfill({json:{cleared:true}});});
      await page.route('**/api/chat', async route => {
        submissions++;
        const query = route.request().postDataJSON().message;
        const reply = "Luna is a fictional 3-year-old cat. She prefers calm surroundings. <img src=x onerror=alert(1)>";
        saved.push({role:'user',content:query}, {role:'assistant',content:reply});
        await route.fulfill({json:{reply,response_time_ms:1200,tokens_used:125,log_saved:true}});
      });
      await page.goto('http://127.0.0.1:8000/');
      await page.waitForFunction(() => !document.querySelector('#send').disabled);
      await page.getByRole('heading', {name:'Pawli, your adoption companion'}).waitFor();
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.locator('#question').fill("I'm alex. Tell me about Luna.");
      await page.locator('#send').click();
      assert.match(await page.locator('#status').textContent(), /remove personal details/);
      assert.equal(submissions,0);
      await page.locator('#question').fill('Tell me about Luna.');
      await page.locator('#question').press('Shift+Enter');
      assert.match(await page.locator('#question').inputValue(), /\n$/);
      assert.equal(submissions,0);
      await page.locator('#question').press('Enter');
      await page.waitForFunction(() => document.querySelector('#status').textContent.includes('Saved locally'));
      assert.equal(submissions,1);
      assert.equal(await page.locator('#messages img').count(),0);
      assert.match(await page.locator('#messages').textContent(), /<img/);
      await page.reload();
      await page.waitForFunction(() => document.querySelector('#status').textContent.includes('restored'));
      assert.equal(await page.locator('.message.user').count(),1);
      page.once('dialog', dialog => dialog.accept());
      await page.locator('#clear-chat').click();
      await page.waitForFunction(() => document.querySelector('#status').textContent.includes('deleted'));
      assert.equal(await page.locator('.message.user').count(),0);
      assert.equal(saved.length,0);
      assert.equal(errors.length,0);
      await page.screenshot({path:path.join(output, `${width}.png`), fullPage:true});
      checks.push({width, status:'PASS', checks:['persona and welcome','no horizontal overflow','privacy before request','Shift+Enter newline','Enter sends once','HTML displayed as text','history restoration','clear confirmation','no JavaScript errors'], evidence:'real browser rendering; simulated chat/history/reset responses; local page and assets', browser:browser.version()});
      await context.close();
    }
  } finally {await browser.close();}
  fs.writeFileSync(path.join(output,'results.json'), JSON.stringify(checks,null,2));
  console.log(JSON.stringify(checks,null,2));
})().catch(e => {console.error(e);process.exitCode=1;});
