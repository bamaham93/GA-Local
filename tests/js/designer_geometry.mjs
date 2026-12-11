import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';
const root = fileURLToPath(new URL('../../greenacres/static/shed_designer/', import.meta.url));
const mod = file => import(pathToFileURL(`${root}/${file}`).href);
const canvases=[];
globalThis.document={body:{dataset:{colorsUrl:'/designer/colors/'}}, cookie:'csrftoken=test', createElement:()=>{
  const calls=[];
  const ctx = new Proxy({createImageData:(w,h)=>({data:new Uint8ClampedArray(w*h*4)}),createLinearGradient:()=>({addColorStop(){}})}, {
    get:(obj,key)=>key in obj ? obj[key] : (...args)=>calls.push([key,...args]),
    set:(obj,key,value)=>(obj[key]=value,true),
  });
  const c={width:0,height:0,calls,getContext:()=>ctx};canvases.push(c);return c;
}};
const openings = await mod('openings.js');
assert(openings.liteOptions('single').some(x=>x.id==='15lite'));
assert(openings.liteOptions('double6').some(x=>x.id==='15lite'));
assert(!openings.liteOptions('double5').some(x=>x.id==='15lite'));
assert.equal(openings.normalizeDoor({type:'single',finish:'fiberglass',lite:'15lite'}).lite,'15lite');
const {buildPlan}=await mod('plan.js');
const cfg={length:16,width:10,style:'a-frame',wallBack:6.5,wallFront:6.5,siding:'panel',trimLevel:'signature',roof:'shingles',colors:{siding:'#737985',trim:'#c6cad0',roof:'#34373d',door:'#737985',shutter:'#111111'},walls:{front:[{type:'single',x:0,finish:'fiberglass',lite:'15lite',hung:'ph80'},{type:'win24x36',x:-5}],back:[{type:'double5',x:0}],left:[{type:'win18x27',x:1}],right:[{type:'garage',x:0}]}};
const plan=buildPlan(cfg);
const find=(g,name)=>{const result=[];g.traverse(x=>{if(x.name===name)result.push(x)});return result;};
assert.equal(find(plan,'plan-window').length,2);
assert.equal(find(plan,'plan-door').length,3);
assert.deepEqual(find(plan,'door-width').map(x=>x.userData.text),["3'","5'","8'"]);
const win=find(plan,'plan-window')[0];
assert.equal(win.children[0].geometry.parameters.width,2);
assert.equal(win.children[0].geometry.parameters.height,0.32);
assert.equal(win.children[0].position.z,0);
assert.equal(find(plan,'door-swings').length,2);
assert(find(plan,'door-swings').every(x=>!x.visible));
const swings=find(buildPlan(cfg,true),'door-swings');
assert(swings.every(x=>x.visible));
const single=swings[0];
const leaf=single.children[1].geometry.attributes.position;
assert.equal(leaf.getX(0),1.5); // right jamb, as seen while entering
assert.equal(leaf.getX(1),1.5);
assert.equal(leaf.getZ(1),3);   // outward
assert.equal(swings[1].children.length,4);
const {buildShed}=await mod('shed.js');
const model=buildShed(cfg);
const casing=[];model.traverse(x=>{const p=x.geometry?.parameters;if(p?.width===2.2 && p.depth===0.14)casing.push(x);});
assert.equal(casing.length,2); // matching cap and sill, beyond both side boards
const doorCanvas=canvases.find(c=>c.width===256&&c.height>400);
assert(doorCanvas);
const glass=doorCanvas.calls.find(c=>c[0]==='rect');
assert(glass);
const slabHeight=80/12-0.12;
assert(Math.abs(glass[2]/doorCanvas.height*slabHeight - 4/12)<1e-8);
assert(Math.abs((1-(glass[2]+glass[4])/doorCanvas.height)*slabHeight - 6/12)<1e-8);
const muntins=doorCanvas.calls.filter(c=>c[0]==='lineTo');
assert.equal(muntins.length,6); // 2 vertical + 4 horizontal dividers => 15 panes
const colors=await mod('colors.js');
let serverColors=null;
globalThis.fetch=async (url,opts={})=>{
 if(opts.method==='POST'){serverColors=JSON.parse(opts.body);return {ok:true};}
 if(opts.method==='DELETE'){serverColors=null;return {ok:true};}
 if(url==='/designer/colors/')return {ok:true,json:async()=>({colors:serverColors})};
 return {ok:false};
};
await colors.loadCatalog();
const custom=[{name:'First',hex:'#123456',use:Object.fromEntries(colors.PARTS.map(([p])=>[p,'all']))},{name:'Second',hex:'#abcdef',use:Object.fromEntries(colors.PARTS.map(([p])=>[p,'all']))}];
await colors.saveCatalog(custom);
await colors.loadCatalog();
for(const [part] of colors.PARTS)assert.deepEqual(colors.availableColors(part,'signature').map(x=>x[0]),['First','Second']);
globalThis.fetch=async()=>({ok:false});
await assert.rejects(colors.saveCatalog([...custom].reverse()));
assert.deepEqual(colors.getCatalog(),custom); // failed writes leave the shared order intact
console.log('PASS: door options, glass margins/grid, trim cap/sill, floor-plan symbols, right-hinged outswing, shared selectors and failed-save preservation');
