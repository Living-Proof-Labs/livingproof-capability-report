// SPDX-License-Identifier: Apache-2.0
// Local rendered-page probe; no injected sizing script or viewer modification.
const assert=require("node:assert/strict");
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 const page=await browser.newPage({viewport:{width:Number(process.env.VIEWPORT||390),height:844},isMobile:true,hasTouch:true});
 const url=new URL(process.argv[2]); if(!['localhost','127.0.0.1'].includes(url.hostname))throw Error('Use a loopback report URL');
 await page.goto(url.href);
 await page.getByRole('tab',{name:/Health/}).click();
 const iframe=page.locator('iframe[title="Recorded replay"]');await iframe.scrollIntoViewIfNeeded();
 const frame=await (await iframe.elementHandle()).contentFrame();
 await frame.waitForFunction(()=>Number(document.querySelector('#timeline').max)>0);

 await page.waitForTimeout(300);
 const dimensions=await frame.evaluate(()=>({height:innerHeight,scrollHeight:document.documentElement.scrollHeight,width:innerWidth}));
 assert(dimensions.scrollHeight<=dimensions.height+1);
 const timeline=frame.locator('#timeline');await timeline.scrollIntoViewIfNeeded();
 const box=await timeline.boundingBox(),cdp=await page.context().newCDPSession(page);
 const before=await timeline.inputValue();
 for(const [type,x] of [['touchStart',box.x+box.width*.3],['touchMove',box.x+box.width*.7],['touchEnd',0]]) await cdp.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'?[]:[{x,y:box.y+box.height/2}]});
 const after=await timeline.inputValue(); assert.notEqual(after,before);
 await timeline.focus();await page.keyboard.press('ArrowRight');assert.equal(Number(await timeline.inputValue()),Number(after)+1);
 const parentBefore=await page.evaluate(()=>scrollY),childBefore=await frame.evaluate(()=>scrollY);
 const outer=await iframe.boundingBox();const x=outer.x+outer.width*.8, y=600;
 await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});
 for(let d=40;d<=240;d+=40)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x,y:y-d}]});
 await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
 await page.waitForTimeout(350);
 console.log(JSON.stringify({viewport:Number(process.env.VIEWPORT||390),dimensions,touchScrub:{before,after,changed:before!==after},scroll:{parentBefore,parentAfter:await page.evaluate(()=>scrollY),childBefore,childAfter:await frame.evaluate(()=>scrollY)},sandbox:await iframe.getAttribute('sandbox')}));
 assert.equal(await frame.evaluate(()=>scrollY),0);assert(await page.evaluate(()=>scrollY)>parentBefore);
 await frame.locator('summary').filter({hasText:'Input identity'}).click();
 await page.waitForTimeout(200);
 const identity=frame.locator('#identity'); await identity.scrollIntoViewIfNeeded();
 const innerBox=await identity.boundingBox();
 const nestedBefore=await identity.evaluate(e=>e.scrollTop), outerBefore=await page.evaluate(()=>scrollY);
 const tx=innerBox.x+innerBox.width*.6,ty=Math.min(680,innerBox.y+200);
 await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:tx,y:ty}]});
 for(let d=30;d<=180;d+=30)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:tx,y:ty-d}]});
 await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
 await page.waitForTimeout(350);
 console.log(JSON.stringify({expandedIdentity:{height:await identity.evaluate(e=>e.clientHeight),scrollHeight:await identity.evaluate(e=>e.scrollHeight),nestedBefore,nestedAfter:await identity.evaluate(e=>e.scrollTop),outerBefore,outerAfter:await page.evaluate(()=>scrollY)}}));
 const innerScrollers=await frame.evaluate(()=>Array.from(document.querySelectorAll('*')).filter(e=>['auto','scroll'].includes(getComputedStyle(e).overflowY)&&e.scrollHeight>e.clientHeight+1).map(e=>({tag:e.tagName,id:e.id,height:e.clientHeight,scrollHeight:e.scrollHeight})));
 console.log(JSON.stringify({innerScrollers}));
 // The approved old asset retains its own diagnostic cap; Health #44 removes it separately.
 await browser.close();
})().catch(error=>{console.error(error);process.exit(1)});
