const p=(await taskSpace(config.space)).page(config.page);const ids=new Set();const blocks=new Set();let end=false;const redSteps=new Set();
for(let y=0,k=0;k<100;k++,y+=520){
 const d=await p.evaluate(n=>{const sc=document.querySelector('.bear-web-x-container');sc.scrollTop=n;return [sc.scrollTop,sc.scrollHeight-sc.clientHeight];},y);
 const res=await p.evaluate(async()=>{await new Promise(r=>setTimeout(r,650));return {red:[...document.querySelectorAll('span')].filter(e=>!e.childElementCount&&getComputedStyle(e).color==='rgb(216, 57, 49)'&&/^\d\.\d\d\s+(失败|阻塞)/.test(e.innerText)).map(e=>e.innerText.slice(0,4)),blocks:[...document.querySelectorAll(".docx-image-block[data-block-id]")].map(e=>e.getAttribute("data-block-id")),ids:[...document.querySelectorAll('img.docx-image')].filter(e=>e.complete&&e.naturalWidth>0).map(e=>e.closest('[data-block-id]').getAttribute('data-block-id')),tail:document.body.innerText.includes('已退出房间并返回语音房推荐列表')};});
 for(const step of res.red)redSteps.add(step);for(const id of res.blocks)blocks.add(id);for(const id of res.ids)ids.add(id);end ||= res.tail;
 if(d[0]>=d[1]-2&&end)break;
}
console.log('标红的执行记录',Array.from(redSteps));console.log('在线已加载实际截图',ids.size,'截图块',blocks.size,'已见最后退房步骤',end);
await p.evaluate(()=>{document.querySelector('.bear-web-x-container').scrollTop=0;});
