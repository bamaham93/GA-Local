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
// Rebuilding a design reuses its boxes and bitmaps, so the viewer has nothing new to send to the GPU.
const boxes=root=>{const found=[];root.traverse(x=>{if(x.geometry?.type==='BoxGeometry')found.push(x.geometry)});return found;};
const maps=root=>{const found=new Set();root.traverse(x=>{for(const t of [x.material?.map,x.material?.bumpMap])if(t)found.add(t)});return [...found];};
const versions=maps(model).map(t=>t.source.version);
const rebuilt=buildShed(cfg);
assert.deepEqual(boxes(rebuilt).map(g=>g.uuid),boxes(model).map(g=>g.uuid));
assert.deepEqual(maps(rebuilt).map(t=>t.uuid),maps(model).map(t=>t.uuid));
assert.deepEqual(maps(model).map(t=>t.source.version),versions);
// A size that was disposed of is made again instead of handing out the freed geometry.
const freed=boxes(model)[0];freed.dispose();
assert.notEqual(boxes(buildShed(cfg))[0],freed);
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
// The floor is 8.625 inches above skid bottoms; all window types default to a 40-inch sill.
const closeTo = (actual, expected) => assert(Math.abs(actual - expected) < 1e-6, `${actual} != ${expected}`);
const windowGlass = (shed, spec, wall) => {
  const found = [];
  shed.traverse(mesh => {
    const p = mesh.geometry?.parameters;
    if (mesh.userData.wall === wall && p?.width === spec.w - 0.1 && p.height === spec.h - 0.1 && p.depth === 0.04) found.push(mesh);
  });
  assert.equal(found.length, 1);
  return found[0];
};
for (const [type, spec] of Object.entries(openings.OPENING_TYPES).filter(([, s]) => s.kind === 'window')) {
  const tall = buildShed({...cfg, wallBack: 9, wallFront: 9, walls: {front: [{type, x: 0}], back: [], left: [], right: []}});
  const floor = tall.getObjectByName('interior-floor');
  const floorTop = floor.position.y + floor.geometry.parameters.height / 2;
  closeTo(floorTop * 12, 8.625);
  const bottom = windowGlass(tall, spec, 'front').position.y - spec.h / 2;
  closeTo((bottom - floorTop) * 12, 40);
  closeTo(bottom * 12, 48.625);
}
const normalWindow = openings.OPENING_TYPES.win24x36;
const standard = buildShed({...cfg, wallBack: 76/12, wallFront: 76/12, walls: {front: [{type: 'win24x36', x: 0}], back: [], left: [], right: []}});
closeTo((windowGlass(standard, normalWindow, 'front').position.y - normalWindow.h / 2) * 12, 48.625);
const transom = openings.OPENING_TYPES.win24x47;
const short = buildShed({...cfg, wallBack: 6, wallFront: 6, walls: {front: [{type: 'win24x47', x: 0}], back: [], left: [], right: []}});
const shortGlass = windowGlass(short, transom, 'front');
assert(shortGlass.position.y - transom.h / 2 < 48.625 / 12);
closeTo(shortGlass.position.y + transom.h / 2, 8.625 / 12 + 6);
// NED casing and the soffit also constrain available headroom without raising the wall.
const ned = buildShed({...cfg, trimLevel: 'newengland', wallBack: 6, wallFront: 6, walls: {front: [{type: 'win24x47', x: 0, windowTrim: true}], back: [], left: [], right: []}});
closeTo(windowGlass(ned, transom, 'front').position.y + transom.h / 2 + 0.34, 8.625 / 12 + 6 - 0.42);
// Mini Barn gable height is checked at both edges of the window.
const mini = buildShed({...cfg, style: 'barn', width: 6, wallBack: 4, wallFront: 4, walls: openings.miniBarnDefaultWalls(6)});
const miniSpec = openings.OPENING_TYPES.win18x27;
const miniGlass = windowGlass(mini, miniSpec, 'right');
assert(miniGlass.position.y - miniSpec.h / 2 <= 48.625 / 12 + 1e-6);
const profile = (await mod('geometry.js')).roofProfile('barn', 6, 4);
const [z1, y1] = profile[2], [z2, y2] = profile[3];
const gableTop = 8.625 / 12 + y1 + (y2 - y1) * (miniSpec.w / 2 - z1) / (z2 - z1);
assert(miniGlass.position.y + miniSpec.h / 2 <= gableTop + 1e-6);
const colors=await mod('colors.js');
const uses={siding:'all',trim:'all',roof:'off',door:'all',shutter:'all'};
const roofUses={siding:'off',trim:'off',roof:'all',door:'off',shutter:'off'};
const canonical=[
 {id:'paint:Whi',name:'White',hex:null,parts:['siding','trim','door','shutter'],use:uses,siding_materials:['vinyl','paint'],roof_types:[]},
 {id:'paint:Clay',name:'Clay',hex:null,parts:['siding','trim','door','shutter'],use:uses,siding_materials:['vinyl','paint'],roof_types:[]},
 {id:'paint:Khaki',name:'Khaki',hex:null,parts:['siding','trim','door','shutter'],use:uses,siding_materials:['vinyl'],roof_types:[]},
 {id:'paint:IrOre',name:'Iron Ore',hex:null,parts:['siding','trim','door','shutter'],use:uses,siding_materials:['paint'],roof_types:[]},
 {id:'roof:DBla',name:'Dual Black',hex:null,parts:['roof'],use:roofUses,siding_materials:[],roof_types:['shingles']},
 {id:'roof:dwood',name:'Drift Wood',hex:null,parts:['roof'],use:roofUses,siding_materials:[],roof_types:['metal']},
];
let server={colors:canonical,revision:null};
globalThis.fetch=async (url,opts={})=>{
 if(opts.method==='POST') {
   const payload=JSON.parse(opts.body);
   assert.equal(payload.revision,server.revision);
   server={colors:payload.colors.map(c=>({...canonical.find(d=>d.id===c.id),...c})),revision:'saved'};
 }
 return {ok:true,json:async()=>server};
};
await colors.loadCatalog();
const recoveredLegacy=colors.clean([{name:'White',hex:'#ffffff',use:uses}])[0];
assert.equal(Object.hasOwn(recoveredLegacy,'siding_materials'),false);
assert.equal(Object.hasOwn(recoveredLegacy,'roof_types'),false);
assert.deepEqual(colors.availableColors('siding','signature',{siding:'paint'}).map(x=>x[1]),['paint:Whi','paint:Clay','paint:IrOre']);
assert.deepEqual(colors.availableColors('siding','signature',{siding:'vinyl'}).map(x=>x[1]),['paint:Whi','paint:Clay','paint:Khaki']);
assert.deepEqual(colors.availableColors('trim','signature').map(x=>x[1]),['paint:Whi','paint:Clay','paint:IrOre']);
assert.deepEqual(colors.availableColors('roof','signature',{roof:'shingles'}).map(x=>x[1]),['roof:DBla']);
assert.deepEqual(colors.availableColors('roof','signature',{roof:'metal'}).map(x=>x[1]),['roof:dwood']);
assert.equal(colors.colorValueOf('paint:Whi'),'#888888');
const editorRevision=colors.exportCatalog().revision;
const configured=[{...canonical[1],hex:'#123456'},{...canonical[0],hex:'#123456'}];
await colors.saveCatalog(configured);
await colors.loadCatalog();
await assert.rejects(colors.saveCatalog(configured, editorRevision));
for(const part of ['siding','trim'])assert.deepEqual(colors.availableColors(part,'signature').map(x=>x[1]),['paint:Clay','paint:Whi']);
assert.equal(colors.colorNameOf('paint:Whi'),'White');
assert.equal(colors.colorNameOf('paint:Clay'),'Clay');
assert.equal(colors.colorValueOf('paint:Whi'),'#123456');
assert.equal(colors.colorIdOf('#987654','siding'),'#987654'); // Legacy designs keep their unmatched preview.
const before=colors.getCatalog();
globalThis.fetch=async()=>({ok:false,json:async()=>({error:'Conflict'})});
await assert.rejects(colors.saveCatalog([...configured].reverse()),/Conflict/);
assert.deepEqual(colors.getCatalog(),before);
const embedded={textContent:JSON.stringify(server)};
globalThis.document.getElementById=id=>id==='designer-color-catalog'?embedded:null;
globalThis.fetch=async()=>{throw new Error('Anonymous API read attempted')};
await colors.loadCatalog();
assert.deepEqual(colors.getCatalog(),before);
console.log('PASS: geometry, window heights, stable model color identities, shared order, missing previews, failed-save protection and public palette loading');

// Staff recover both legacy browser settings and an old shared file without deleting either source.
const oldBrowser = [{name:'White',hex:'#abcdef',use:uses}];
const oldFile = [{name:'Clay',hex:'#fedcba',use:uses}];
const storage = new Map([['shed.colors.v1',JSON.stringify(oldBrowser)]]);
globalThis.localStorage = {getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)};
globalThis.document.body.dataset.canManageColors = 'true';
const recovered=[];
globalThis.fetch=async (url,options={})=>{
 if(String(url).endsWith('/colors.json'))return {ok:true,json:async()=>oldFile};
 if(options.method==='POST')recovered.push(JSON.parse(options.body).legacy);
 return {ok:true,json:async()=>server};
};
await colors.loadCatalog();
assert.deepEqual(recovered.map(rows=>rows[0].name),['White','Clay']);
assert.equal(storage.get('shed.colors.v1'),JSON.stringify(oldBrowser));
assert(storage.has('shed.colors.recovered.v2'));
assert(storage.has('shed.colors.file-recovered.v2'));
console.log('PASS: legacy browser and shared-file recovery retain their original source data');

for (const [kind, count] of [['transom',2], ['frontier',3], ['country',3], ['country_doors',3], ['reverse_gable',0]]) {
  const shed = buildShed({...cfg, style:'classic', dormer:kind});
  assert.equal(find(shed, 'dormer-' + kind).length, 1);
  assert.equal(find(shed, 'dormer-window').length, count);
  shed.traverse(obj => {
    if (obj.geometry) assert(obj.geometry.attributes.position.array.every(Number.isFinite));
  });
}
assert.equal(find(model, 'dormer-window').length, 0);

const { wallHeights } = await mod('settings.js');
const { STYLES, sizesFor } = await mod('data.js');
const { roofProfile } = await mod('geometry.js');
assert.deepEqual(wallHeights('a-frame'), {front:78/12, back:78/12});
assert.deepEqual(wallHeights('monterey'), {front:78/12, back:93/12});
for (const width of [6,8,10,12]) {
  assert.deepEqual(wallHeights('studio',false,width), {front:6+width/4, back:6});
}
for (const [id, pitch] of [['monterey',6], ['quaker',7]]) {
  const {back, front} = wallHeights(id);
  const [[z0,y0],[z1,y1],[z2,y2]] = roofProfile(id, 12, back, front);
  assert(Math.abs((y1-y0)/(z1-z0) - pitch/12) < 1e-6);
  assert(Math.abs((y1-y2)/(z2-z1) - pitch/12) < 1e-6);
}
assert.equal(openings.migrateType('window'), 'win24x36');
assert.equal(openings.DEFAULT_WINDOW, 'win18x27');
for (const st of STYLES) {
  for (const [w,l] of sizesFor(st)) {
    assert.notEqual(w,14);
    if (st.garage) assert(w >= 12 && l >= 16);
    if (st.id === 'mini-barn') continue;
    const walls = openings.defaultWalls(l,w,st.garage,false,true);
    const items = Object.values(walls).flat();
    assert.equal(items.filter(o => o.type === 'garage').length, st.wide ? 2 : st.garage ? 1 : 0);
    assert.equal(items.filter(o => o.type === 'win18x27').length, st.wide ? 3 : w <= 6 ? 1 : 2);
  }
}

// The height in the warning is the height drawn, on every wall of every style, at the usual and at lower walls.
const { woodDoorHeight } = await import('../../greenacres/static/shed_designer/import-placement.js');
const { getSettings, saveSettings: keep, resetSettings: undo } = await import('../../greenacres/static/shed_designer/settings.js');
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
for (const cutBy of [0, 2, 9]) for (const st of STYLES.filter(x => x.id !== 'mini-barn' && !x.garage)) for (const trimLevel of ['signature', 'newengland']) {
  await undo();
  const usual = wallHeights(st.id, false, 12);
  if (cutBy) keep({ ...getSettings(), styleWalls: { [st.id]: { front: usual.front - cutBy / 12, back: usual.back - cutBy / 12 } } });
  const { front, back } = wallHeights(st.id, false, 12);
  for (const wall of ['front', 'back', 'left', 'right']) for (const type of ['single', 'double6']) for (const x of [0, 1.5]) {
    const door = openings.normalizeDoor({ type, x });
    const shed = buildShed({ ...cfg, style: st.profile, width: 12, trimLevel, wallFront: front, wallBack: back, walls: { [wall]: [door] } });
    let slab;
    shed.traverse(m => { if (!slab && m.userData.wall === wall && m.geometry?.type === 'BoxGeometry') slab = m; });
    const expected = woodDoorHeight({ style: st.id, width: 12, length: cfg.length, trimLevel, wallRaise: 0, walls: { [wall]: [door] } }, wall, door);
    assert(Math.abs(slab.geometry.parameters.height - expected) < 0.02, `${st.id} ${trimLevel} ${wall} ${type} -${cutBy}": drawn ${slab.geometry.parameters.height * 12}, warned ${expected * 12}`);
  }
}
await undo();

// Standard doors are drawn between 66 inches and full height, with their trim under the wall, on every Quaker, Monterey and Studio wall.
for (const id of ['quaker', 'monterey', 'studio']) for (const trimLevel of ['signature', 'newengland']) {
  const { front, back } = wallHeights(id, false, 12);
  const { profile } = STYLES.find(st => st.id === id);
  for (const type of ['single', 'double5', 'double6', 'double8']) for (const finish of openings.finishOptions(type).map(f => f.id)) for (const wall of ['front', 'back', 'left', 'right']) {
    const door = openings.normalizeDoor({ type, finish, x: 0 });
    const shed = buildShed({...cfg, style: profile, width: 12, trimLevel, wallFront: front, wallBack: back, walls: {[wall]: [door]}});
    const parts = [];
    shed.traverse(m => { if (m.userData.wall === wall && m.geometry?.type === 'BoxGeometry') parts.push(m); });
    const label = `${id} ${trimLevel} ${wall} ${finish} ${type}`;
    const slab = parts[0].geometry.parameters.height;
    assert(slab >= 66/12 - 1e-6 && slab <= 6 + 1e-6, `${label}: ${slab * 12}`);
    // Tilted X braces stay inside the frame, so only the upright parts reach the top.
    const top = Math.max(...parts.filter(m => !m.rotation.z).map(m => m.position.y + m.geometry.parameters.height / 2));
    const wallTop = 8.625/12 + (wall === 'front' ? front : wall === 'back' ? back : Math.min(front, back) + 1);
    assert(top <= wallTop + 1e-6, `${label}: door top ${top * 12} is above the wall ${wallTop * 12}`);
  }
}

// The 8' double door is 8' between the jack studs, with the trim outside that, like the 5' and 6' doors.
for (const [type, feet] of [['double5', 5], ['double6', 6], ['double8', 8]]) for (const trimLevel of ['signature', 'newengland']) {
  const shed = buildShed({ ...cfg, length: 20, trimLevel, walls: { front: [openings.normalizeDoor({ type, x: 0 })] } });
  const parts = [];
  shed.traverse(m => { if (m.userData.wall === 'front' && m.geometry?.type === 'BoxGeometry') parts.push(m); });
  const slab = parts[0].geometry.parameters.width;
  const outside = Math.max(...parts.filter(m => !m.rotation.z).map(m => Math.abs(m.position.x) + m.geometry.parameters.width / 2));
  assert.equal(slab, feet, `${type} ${trimLevel} opening`);
  assert(Math.abs(outside - (feet / 2 + 2.5 / 12)) < 1e-6, `${type} ${trimLevel} trim starts at the opening`);
}
// It only comes in wood, even in a design that says otherwise, and needs a wall that can hold it.
assert.deepEqual(openings.normalizeDoor({ type: 'double8', finish: 'fiberglass', lite: '9lite', hung: 'ph80', x: 0 }),
  { type: 'double8', finish: 'wood', lite: 'standard', hung: 'slab', x: 0 });
assert.equal(openings.findSpot([], { type: 'double8' }, 8, false), null);
assert.notEqual(openings.findSpot([], { type: 'double8' }, 10, false), null);
