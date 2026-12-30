const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const path = require("node:path");

async function testSharedQueue(context,page,url){
  await page.goto(url);
  await page.waitForFunction(()=>data&&!locked&&!!document.querySelector(".bar"));
  const before=await page.evaluate(()=>({revision:data.revision,study:data.day.study}));
  // Simulate a pending write left by the previous localStorage-only version.
  await page.evaluate(()=>{
    const event=eventFor("minutes",{activity:"study",mode:"add"},{minutes:2});
    localStorage.setItem(pendingKey(),JSON.stringify([{event,base:data.revision}]));
  });
  await context.setOffline(true);
  const reopen=async()=>{
    const tab=await context.newPage();
    await tab.goto(url);
    await tab.waitForFunction(()=>offline&&queue.length>0&&!locked);
    return tab;
  };
  await page.close();
  const [a,b]=await Promise.all([reopen(),reopen()]);
  const add=(tab,minutes)=>tab.evaluate(n=>push(eventFor("minutes",
      {activity:"study",mode:"add"},{minutes:n})),minutes);
  await Promise.all([add(a,3),add(b,5)]);
  await Promise.all([a.close(),b.close()]);
  const [first,second]=await Promise.all([reopen(),reopen()]);
  for(const tab of [first,second]){
    assert.deepEqual(await tab.evaluate(()=>queue.map(e=>e.event.minutes).sort()),[2,3,5]);
  }
  await context.setOffline(false);
  await Promise.all([first,second].map(tab=>tab.waitForFunction(
    rev=>!offline&&!locked&&!queue.length&&data.revision===rev,before.revision+3,{timeout:20000})));
  assert.equal(await first.evaluate(()=>data.day.study),before.study+10);
  await second.close();
  await first.evaluate(async()=>{
    for(let n=0;n<32;n++){
      const event=eventFor("minutes",{activity:"bass",mode:"add"},{minutes:1});
      await api("events",{event,store:data.store});
    }
    await poll(true);
  });
  await first.waitForFunction(r=>data.revision===r&&!locked,before.revision+35);
  assert.equal(await first.evaluate(()=>data.history.length),30);
  const tap=key=>first.locator('[data-action="'+key+'"]').first().tap();
  await tap("day");
  await tap("history");
  await tap("older");
  await first.waitForFunction(()=>older.length>0);
  if(await first.locator('[data-action="older"]').count())await tap("older");
  await first.locator('button[data-action^="correct:"]').first().tap();
  await first.locator("#fixMinutes").waitFor();
  assert.equal(await first.evaluate(()=>findEvent(current().slice(8)).kind),"practice");
  console.log("Passed: legacy migration, two offline tabs, restart, concurrent reconnect, paged history");
}

async function test() {
  const child = spawn(process.env.PYTHON || "python3", ["-u", "-c",
    'from server import Store,listener; s=listener(Store(":memory:")); print(s.server_port); s.serve_forever()'
  ],{cwd:__dirname,stdio:["ignore","pipe","inherit"]});
  let browser;
  try {
    const port = Number((await once(child.stdout,"data"))[0].toString().trim());
    assert.ok(port);
    browser=await chromium.launch({headless:true,channel:process.env.CHANNEL || undefined});
    const context=await browser.newContext({viewport:{width:480,height:320},hasTouch:true});
    const page=await context.newPage(), errors=[];
    page.setDefaultTimeout(5000);
    page.on("pageerror",e=>errors.push(e.message));
    page.on("dialog",d=>d.accept());
    const url="http://127.0.0.1:"+port;
    const tap=key=>page.locator('[data-action="'+key+'"]').first().tap();
    const shot=async name=>{
      if(process.env.CAPTURES)await page.screenshot({path:path.join(process.env.CAPTURES,"growth-"+name+".png")});
    };
    const fits=async()=>{
      const dims=await page.evaluate(()=>[document.documentElement.scrollWidth,document.documentElement.scrollHeight]);
      assert.deepEqual(dims,[480,320]);
    };
    const state=()=>page.evaluate(()=>fetch("/api/state",{headers:{"X-Growth":"1"}}).then(r=>r.json()));
    const ready=async()=>page.locator(".bar").first().waitFor();
    const updated=rev=>page.waitForFunction(n=>data?.revision===n&&!locked,rev);
    await page.goto(url);
    await ready();
    assert.equal(await page.locator(".bar").first().evaluate(el=>getComputedStyle(el).cursor),"pointer");
    await page.goto(url+"/?kiosk=1");
    await ready();
    const noPointer=async()=>assert.deepEqual(await page.evaluate(()=>[...new Set(
      Array.from(document.querySelectorAll("*"),el=>getComputedStyle(el).cursor)
    )]),["none"]);
    await page.mouse.move(240,85);
    await noPointer();
    await fits();
    await shot("empty");
    assert.equal(await page.locator(".bar").count(),3);
    await tap("day");
    await tap("sync");
    await page.getByText(/暂无拉取回执/).waitFor();
    await page.evaluate(async()=>{
      const now=new Date().toISOString();
      await api("inbox",{checked:now,last:now,online:true,accepted:0,pending:1,
        errors:["test-id-1 · 格式或字段待核对"],probes:["algo","interview","mock"]});
      await poll();
    });
    await page.getByText("项目收件箱 · 拉取正常").waitFor();
    await page.getByText("连通测试 · 算法、面经、模拟").waitFor();
    await page.getByText(/test-id-1/).waitFor();
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),480);
    await shot("inbox");
    assert.equal((await state()).revision,0);
    await tap("back");
    await tap("back");
    await tap("radar:0");
    await noPointer();
    await fits();
    await shot("radar");
    assert.equal(await page.locator("polygon").count(),5);
    await tap("topic:0");
    await page.locator("summary").tap();
    await page.locator(".nav").filter({hasText:"Merge Sort"}).tap();
    assert.equal(await page.inputValue("#name"),"Merge Sort");
    await noPointer();
    assert.equal(await page.inputValue("#topic"),"0");
    await page.selectOption("#stage","3");
    await page.check("#verified");
    await page.fill("#minutes","25");
    await page.locator("button[type=submit]").tap();
    await updated(1);
    assert.equal((await state()).scores[1],.126);
    await tap("back");
    await tap("back");
    await tap("day");
    await tap("step:bass:10");
    await tap("minutes:bass");
    await updated(2);
    await tap("outside");
    await updated(3);
    await tap("back");
    assert.equal(await page.locator(".percent").first().textContent(),"100.0000%");
    await tap("bass");
    await tap("rate:0");
    await page.selectOption("#level","3");
    await page.locator("button[type=submit]").tap();
    await updated(4);
    await tap("back");
    await page.evaluate(()=>toast.hidden=true);
    await shot("progress");
    await tap("day");
    await context.setOffline(true);
    await tap("step:study:5");
    await tap("minutes:study");
    await page.waitForFunction(()=>offline&&queue.length===1&&!locked);
    await page.reload();
    await ready();
    await noPointer();
    await page.waitForFunction(()=>offline&&queue.length===1&&!locked);
    await context.setOffline(false);
    // Some browsers resume via the 5 s poll, not an immediate online event.
    await page.waitForFunction(
      ()=>data?.revision===5&&!locked&&!offline&&queue.length===0,
      null, {timeout:15000}
    );
    assert.equal((await state()).day.study,30);
    await tap("radar:0");
    await tap("radar:1");
    await fits();
    await page.evaluate(()=>toast.hidden=true);
    await shot("personal");
    assert.equal(await page.locator("polygon.area").count(),0);
    await page.setViewportSize({width:375,height:760});
    await shot("phone");
    const graph=await page.locator(".radar").boundingBox();
    assert.ok((await page.locator(".metric").first().boundingBox()).y>=graph.y+graph.height-1);
    await tap("axis:3");
    await page.fill("#criterion","步行");
    await page.fill("#unit","公里");
    await page.fill("#target","5");
    await page.fill("#actual","0");
    await page.locator("button[type=submit]").tap();
    await updated(6);
    await tap("axis:4");
    for(let i=0;i<3;i++)await page.fill("#n"+i,"30");
    await page.locator("button[type=submit]").tap();
    await updated(7);
    await tap("back");
    await tap("google");
    await tap("check:1");
    await page.locator(".terms").first().tap();
    await updated(8);
    await tap("back");
    await tap("back");
    await tap("radar:0");
    await tap("radar:1");
    assert.equal(await page.locator("polygon.area").count(),1);
    await page.setViewportSize({width:480,height:320});
    await page.evaluate(()=>toast.hidden=true);
    await shot("filled");
    await fits();
    await tap("back");
    await tap("day");
    await tap("history");
    await page.locator('button[data-action^="undo:"]').first().tap();
    await updated(9);
    await page.locator('button[data-action^="correct:"]').first().tap();
    await page.selectOption("#stageFix","1");
    await page.locator("button[type=submit]").tap();
    await updated(10);
    assert.equal((await state()).passed,0);
    await page.locator('button[data-action^="undo:"]').first().tap();
    await updated(11);
    assert.equal((await state()).passed,1);
    await page.evaluate(()=>{
      offline=true;
      data.date="2025-12-31";
      if(!advanceCache()||data.scores[0]!==0||data.scores[1]===0||data.scores[2]!==6)throw Error("offline day rollover");
    });
    await page.reload();
    await ready();
    await tap("bass");
    await tap("resources:C");
    await tap("edit:C001");
    await page.fill("#total","10");
    await page.fill("#done","5");
    await page.locator("button[type=submit]").tap();
    await updated(12);
    assert.equal((await state()).scores[2],18.5);
    await tap("new:C");
    await page.fill("#total","6");
    await page.locator("button[type=submit]").tap();
    await updated(13);
    assert.equal((await state()).scores[2],18.5);
    await tap("targets:C");
    await page.check("#C002");
    await page.locator("button[type=submit]").tap();
    await updated(14);
    assert.equal((await state()).scores[2],12.25);
    await tap("back");
    await tap("resources:S");
    await tap("new:S");
    await page.check("#done");
    await page.locator("button[type=submit]").tap();
    await updated(15);
    await tap("back");
    await tap("back");
    await tap("day");
    await tap("life");
    await page.fill("#amount","15");
    await page.locator("button[type=submit]").tap();
    await updated(16);
    await tap("back");
    await tap("resources:B");
    await tap("new:B");
    await page.check("#done");
    await page.locator("button[type=submit]").tap();
    await updated(17);
    assert.deepEqual((await state()).reading,[1,1]);
    await page.evaluate(async()=>{
      const tracks=Array.from({length:32},(_,n)=>({code:"S"+String(n+1).padStart(3,"0"),title:"Demo "+(n+1)}));
      await api("events",{event:eventFor("tracklist",{tracks}),base:data.revision});
    });
    await page.reload();
    await ready();
    await tap("bass");
    await page.getByText("1 / 32 首达标").waitFor();
    await tap("resources:S");
    await tap("targets:S");
    assert.equal(await page.locator(".terms input:checked").count(),32);
    await tap("back");
    await tap("edit:S032");
    assert.equal(await page.inputValue("#title"),"Demo 32");
    assert.equal(await page.isChecked("#done"),false);
    assert.deepEqual(errors,[]);
    await testSharedQueue(context,page,url);
    console.log("Passed: kiosk cursor, desktop cursor, home, radar, prefill, touch, scores, offline reload, retry, portrait, goals, undo");
  } finally {
    if(browser)await browser.close();
    child.kill();
  }
}
test().catch(e=>{console.error(e);process.exitCode=1;});
