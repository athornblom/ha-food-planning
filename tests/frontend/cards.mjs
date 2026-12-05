// Runs the cards in Node with a small fake DOM: node tests/frontend/cards.mjs
import fs from 'node:fs';import os from 'node:os';import path from 'node:path';import {pathToFileURL} from 'node:url';
class N{constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.listeners={};this.style={setProperty(){}};this.dataset={};this._cls=new Set();this.checked=false;this.disabled=false;this.value='';this.isConnected=false;
 const s=this._cls;this.classList={add:(...c)=>c.forEach(x=>s.add(x)),remove:c=>s.delete(c),contains:c=>s.has(c),toggle:(c,f)=>{const on=f===undefined?!s.has(c):f;on?s.add(c):s.delete(c);return on}}}
 set className(v){this._cls.clear();String(v).split(' ').filter(Boolean).forEach(x=>this._cls.add(x))} get className(){return[...this._cls].join(' ')}
 append(...k){for(const c of k.flat()){if(c==null)continue;const n=c instanceof N?c:Object.assign(new N('#t'),{_t:String(c)});n.parent=this;this.children.push(n);n.connect?.()}}
 replaceChildren(...k){this.children=[];this.append(...k)} after(n){} replaceWith(){} remove(){if(this.parent)this.parent.children=this.parent.children.filter(c=>c!==this);this.isConnected=false;this.disconnectedCallback?.()}
 connect(){this.isConnected=true;this.connectedCallback?.();}
 attachShadow(){this.shadowRoot=new N('#s');this.shadowRoot.activeElement=null;return this.shadowRoot}
 setAttribute(k,v){if(String(v)==='undefined')throw Error('undefined attr '+k);this.attrs[k]=v}getAttribute(k){return this.attrs[k]}removeAttribute(k){delete this.attrs[k]}toggleAttribute(k,f){f?this.attrs[k]='':delete this.attrs[k]}hasAttribute(k){return k in this.attrs}
 addEventListener(e,f){(this.listeners[e]??=[]).push(f)} removeEventListener(){} focus(){} closest(){return null} get childElementCount(){return this.children.length}
 async click(){for(const f of this.listeners.click||[])await f({target:this,preventDefault(){}})} async fire(e){for(const f of this.listeners[e]||[])await f({target:this,preventDefault(){}})}
 set textContent(v){this.children=[];this._t=String(v);if(/undefined|=>/.test(this._t)&&this.tag!=='style')throw Error('bad text: '+this._t)} get textContent(){return(this._t||'')+this.children.map(c=>c.textContent).join('')}
 all(){return[this,...this.children.flatMap(c=>c.all()),...(this.shadowRoot?this.shadowRoot.all():[])]}
 querySelector(q){const t=q.split(/[ .\[]/)[0];const c=q.match(/^\.([\w-]+)$/);return this.all().find(n=>c?n._cls.has(c[1]):n.tag===t&&q===t)||null}querySelectorAll(){return[]}}
const reg=new Map();const body=new N('body');
const document={documentElement:{style:{overflow:''}},createElement:t=>{const C=reg.get(t);const n=C?new C():new N(t);n.tag=t;return n},createTextNode:t=>Object.assign(new N('#t'),{_t:t}),body:Object.assign(body,{style:{overflow:''}}),addEventListener(){},removeEventListener(){},visibilityState:'visible'};
const ls=new Map();
Object.assign(globalThis,{HTMLElement:N,Node:N,document,customElements:{get:n=>reg.get(n),define:(n,c)=>{if(reg.has(n))throw Error('dup');reg.set(n,c)}},localStorage:{getItem(){return null},setItem(){}},CustomEvent:class{}});
globalThis.window={innerHeight:800,location:{pathname:'/dashboard-mat/recept'},history:{replaceState(){}},dispatchEvent(){},localStorage:{getItem:k=>ls.get(k)??null,setItem:(k,v)=>ls.set(k,v)}};
// Home Assistant loads them as modules; Node needs to be told.
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'fp-'));const from=new URL('../../custom_components/food_planning/frontend/',import.meta.url);
fs.writeFileSync(path.join(dir,'package.json'),'{"type":"module"}');
for(const f of fs.readdirSync(from))fs.copyFileSync(new URL(f,from),path.join(dir,f));
await import(pathToFileURL(path.join(dir,'main.js')));
const assert=(c,m)=>{if(!c){console.log('FAIL',m);process.exitCode=1}else console.log('ok',m)};
const tick=()=>new Promise(r=>setTimeout(r,5));
for(const lang of['sv','en']){
 const calls=[];const subs={};
 const rec={uid:'r1',title:'Sås',ingredients:['500 g färs','salt'],steps:['Sjud 10 min.'],meal:null,categories:['Middag'],total_minutes:20,offers:{},servings:'4',notes:'x'};
 const rows=[{key:'färs',text:'800 g färs',texts:['500 g färs','300 g färs'],recipes:['Sås'],staple:false,on_list:false,optional:false},{key:'olja',text:'olja',texts:['olja'],recipes:['Sås'],staple:false,on_list:false,optional:false},{key:'mjölk',text:'mjölk',texts:['mjölk'],recipes:['Sås'],staple:false,on_list:true,optional:false},{key:'salt',text:'salt',texts:['salt'],recipes:['Sås'],staple:true,on_list:false,optional:true}];
 const hass={entities:{a:{platform:'food_planning',translation_key:'shopping_list',entity_id:'todo.x'},b:{platform:'food_planning',translation_key:'offers_source'}},callWS:async m=>{calls.push(m);if(m.type.endsWith('meals/rows'))return{rows:rows.map(r=>({...r}))};if(m.type.endsWith('shopping/finish'))return{ready:['A','B']};if(m.type.endsWith('meals/shop'))return{added:m.products.length};return{response:{added:1}}},connection:{subscribeMessage:async(cb,m)=>{(subs[m.type]??=[]).push(cb);return()=>{}}}};
 const mk=(tag,cfg)=>{const e=document.createElement(tag);e.setConfig({language:lang,...cfg});e.hass=hass;body.append(e);return e};
 const S=reg.get('ll-strategy-dashboard-food-planning');const dash=await S.generate({language:lang},hass);
 assert(dash.views.map(v=>v.path).join()==='recept,inkopslista,middagar,erbjudanden',lang+' views '+dash.views.map(v=>v.path));
 for(const v of dash.views)for(const c of v.sections[0].cards){assert(reg.has(c.type.replace('custom:','')),lang+' card exists '+c.type);mk(c.type.replace('custom:',''),c)}
 const DATA={recipes:[rec,{...rec,uid:'r2',title:'Soppa',meal:{state:'ready',bought:2,count:2}},{...rec,uid:'r3',title:'Gryta',meal:{state:'on_list',bought:1,count:3}}],kitchen:{ready:[{recipe_uid:'r2',title:'Soppa',total_minutes:20,bought:2,count:2}],on_list:[{recipe_uid:'r3',title:'Gryta',bought:1,count:3}],suggestions:[{recipe_uid:'r1',title:'Sås',reason:'Inte lagad än',total_minutes:20,deals:[{product:'kyckling',deal:false,price:140,pieces:2,chain:'ICA Kvantum',store:'ICA',heading:'Kyckling',discount_percent:null}]}]},weekly_enabled:true,offers_enabled:true,categories:['Middag'],category_descriptions:{}};
 const card=mk('food-planning-card',{});await tick();
 for(const cb of subs['food_planning/recipes/subscribe'])cb(DATA);
 const wk=mk('food-planning-kitchen-card',{});await tick();
 const send=d=>{for(const cb of subs['food_planning/recipes/subscribe'])cb(d)};send(DATA);
 const btn=(root,re)=>root.all().find(n=>n.tag==='button'&&re.test(n.textContent));
 const text=wk._box.textContent;
 assert(['Soppa','Gryta','Sås'].every((x,i,a)=>i===0||text.indexOf(a[i-1])<text.indexOf(x)),lang+' bought, on the list, suggestions in order');
 {const tag=wk.all().find(n=>n._cls.has('offer-tag'));assert(tag&&tag._cls.has('weak')&&/Kyckling 2 (för|for) 140/.test(tag.textContent)&&/ICA Kvantum/.test(tag.textContent),lang+' faded price tag without a stated discount');assert(!/Inte lagad/.test(wk._box.textContent),lang+' no text beside the tag');}
 assert(/1 (av|of) 3/.test(text),lang+' shows how far');
 await btn(wk,/Lagad|Cooked/).click();assert(calls.at(-1).type==='food_planning/recipes/cooked'&&calls.at(-1).uid==='r2',lang+' cooked from the row');
 const removes=wk.all().filter(n=>n.tag==='button'&&n._t==='✕');
 await removes[1].click();assert(calls.at(-1).type==='food_planning/meals/remove'&&calls.at(-1).uid==='r3',lang+' take off the list');
 await removes[2].click();assert(calls.at(-1).action==='remove'&&calls.at(-1).uid==='r1',lang+' remove suggestion');
 await btn(wk,/↻/).click();assert(calls.at(-1).action==='swap',lang+' swap');
 await btn(wk,/Nya förslag|New suggestions/).click();assert(calls.at(-1).action==='plan',lang+' new suggestions');
 const go=()=>btn(wk,/Handla valda|Shop for chosen/);assert(go().disabled,lang+' nothing chosen yet');
 const pick=wk.all().find(n=>n.tag==='input');pick.checked=true;await pick.fire('change');
 assert(!go().disabled,lang+' can shop');send(DATA);assert(!go().disabled&&wk.all().find(n=>n.tag==='input').checked,lang+' choice survives an update');
 await go().click();await tick();
 const chk=body.children.find(c=>c.tag==='food-planning-shop-check');
 assert(chk.all().some(n=>n._t==='800 g färs'),lang+' amounts are summed');
 const boxes=()=>chk.all().filter(n=>n.tag==='input');
 assert(boxes().map(b=>b.checked).join()==='true,true,false,false',lang+' preselected '+boxes().map(b=>b.checked));
 assert(chk.all().filter(n=>n._cls.has('home')).length===3,lang+' no staple button on salt');
 await chk.all().filter(n=>n._cls.has('home'))[1].click();
 assert(calls.some(c=>c.type==='food_planning/staples/set'&&c.product==='olja'&&c.staple),lang+' staple saved');
 assert(boxes().map(b=>b.checked).join()==='true,false,false,false',lang+' staple unticked');
 await chk.all().find(n=>n._cls.has('grow')).click();
 assert(JSON.stringify(calls.at(-1).products)==='["färs"]',lang+' shops only ticked');
 assert(calls.at(-1).recipes.join()==='r1',lang+' for the chosen recipe');
 assert(!body.children.includes(chk),lang+' dialog closed');
 card._open('r1');let d=card._dialog;const cooked=()=>d.all().find(n=>n.tag==='button'&&/Lagad|Cooked|Ångra lagad|Undo cooked/.test(n.textContent)&&!n.attrs['aria-label']);
 assert(!cooked(),lang+' no Lagad on what is not shopped for');
 await btn(d,/Handla|Shop/).click();await tick();let c2=body.children.find(c=>c.tag==='food-planning-shop-check');
 for(const b of c2.all().filter(n=>n.tag==='input')){b.checked=false;await b.fire('change')}
 const all=c2.all().find(n=>n._cls.has('grow'));assert(!all.disabled&&/Allt finns hemma|Everything is at home/.test(all.textContent),lang+' everything at home');
 await all.click();assert(calls.at(-1).type==='food_planning/meals/shop'&&calls.at(-1).products.length===0,lang+' shops for nothing');
 d._editing=true;d._render();assert(cooked(),lang+' Lagad under edit');d._editing=false;d.close();
 card._open('r2');d=card._dialog;
 await cooked().click();assert(calls.at(-1).undo===false&&/Ångra|Undo/.test(cooked().textContent),lang+' cooked then undo shown');
 await cooked().click();assert(calls.at(-1).undo===true&&!/Ångra|Undo/.test(cooked().textContent),lang+' undone');
 d.close();
 {const off=mk('food-planning-offers-card',{title:false});await tick();
 const base={store:'Willys',chain:'Willys',price:26,pieces:2,unit_price:13,description:'',valid_until:'2026-12-06T22:59:59Z',store_id:'s',products:[]};
 for(const cb of subs['food_planning/offers/subscribe'])cb({enabled:true,min_discount:10,stores:[{id:'s',title:'Willys'}],offers:[
 {...base,id:'1',heading:'LÄSK',discount_percent:37,ordinary_price:62,discount_source:'stated',on_list:false,for:[],in_recipes:false},
 {...base,id:'2',heading:'LAX',on_list:false,for:['Laxgryta'],in_recipes:true},
 {...base,id:'3',heading:'SMÖR',on_list:true,for:[],in_recipes:false}]});
 const heads=()=>off._grid.all().filter(n=>n._cls.has('head')).map(n=>n._t).join();
 assert(heads()==='SMÖR,LAX,LÄSK',lang+' list, dinners, then discount: '+heads());
 const why=off._grid.all().filter(n=>n._cls.has('why')).map(n=>n._t);
 assert(why.length===2&&/lista|list/.test(why[0])&&/Laxgryta/.test(why[1]),lang+' says why: '+why);
 assert(!/brukar|usually/.test(off._grid.textContent),lang+' claims nothing about habits');
 assert(off._grid.all().filter(n=>n._cls.has('add')).length===2,lang+' no + on what is on the list');
 assert(!off.all().some(n=>n.tag==='h1'),lang+' no title twice');
 await btn(off,/I era recept|In your recipes/).click();assert(heads()==='LAX',lang+' in your recipes');}
 const list=mk('food-planning-list-card',{list:'shopping'});await tick();
 for(const cb of subs['todo/item/subscribe'])cb({items:[{uid:'1',summary:'Mjölk',status:'needs_action'},{uid:'2',summary:'Bröd',status:'completed'}]});
 const L=list.shadowRoot.textContent;assert(!/Hemma|home/i.test(L.replace(/@media[^]*?}/g,'').replace(/[^]*\.savings[^}]*}/,'')),lang+' list has no Hemma');
 assert(/slås ihop|merged/.test(list.shadowRoot.textContent),lang+' says duplicates are merged');
 for(const cb of subs['food_planning/offers/items/subscribe'])cb({enabled:false,items:{},merging:false});
 assert(!/slås ihop|merged auto/.test(list.shadowRoot.textContent),lang+' but not when that is off');
 {const fin=()=>list.all().find(n=>n._cls.has('finish'));
 assert(fin()&&/Klar med handlingen \(1\)|Done shopping \(1\)/.test(fin().textContent),lang+' finish button under the basket');
 assert(!list.all().some(n=>n.tag==='button'&&/Rensa|Clear/.test(n.textContent)),lang+' no button at the top');
 assert(!/🎉/.test(list.shadowRoot.textContent),lang+' not all done yet');
 for(const cb of subs['todo/item/subscribe'])cb({items:[{uid:'2',summary:'Bröd',status:'completed'}]});
 assert(/🎉/.test(list.shadowRoot.textContent),lang+' all in the basket');
 window.location.pathname='/dashboard-mat/inkopslista';let went=null;window.history.replaceState=(a,b,p)=>{went=p};
 await fin().click();const last=calls.at(-1);assert(last.type==='food_planning/shopping/finish',lang+' finishes');
 for(const cb of subs['todo/item/subscribe'])cb({items:[]});
 assert(/(2|3) (middagar|dinners)/.test(list.shadowRoot.textContent),lang+' says what is bought: '+list.shadowRoot.textContent.slice(-120));
 await btn(list,/Visa middagar|Show dinners/).click();assert(went==='/dashboard-mat/middagar',lang+' to Middagar '+went);
 for(const cb of subs['todo/item/subscribe'])cb({items:[{uid:'9',summary:'Ost',status:'needs_action'}]});
 assert(!/Klart|Done\./.test(list.shadowRoot.textContent),lang+' gone when something new is added');}
 body.children=[];
}
// Every text a card uses exists in both languages.
const S=await import(pathToFileURL(path.join(dir,'strings.js')));
for(const [name,set] of Object.entries(S)){if(typeof set!=='object')continue;assert(JSON.stringify(Object.keys(set.sv))===JSON.stringify(Object.keys(set.en)),name+' same keys in both languages');}
for(const f of fs.readdirSync(from)){if(f==='strings.js')continue;const src=fs.readFileSync(new URL(f,from),'utf8');const all=new Set(Object.values(S).filter(x=>typeof x==='object').flatMap(x=>[...Object.keys(x.sv),...Object.keys(x.sv.shopping??{})]));
 for(const m of src.matchAll(/\b(?:t|tt|this\._t|this\._o)\.([a-z]\w+)/g))if(!all.has(m[1]))assert(false,f+' uses missing text '+m[1]);}
// Middagar says what to do when there is nothing.
{const k=document.createElement('food-planning-kitchen-card');k.setConfig({});k._recipes=[];k._kitchen={ready:[],on_list:[],suggestions:[]};k._weeklyEnabled=false;k._changed();assert(/Inget inhandlat/.test(k._box.textContent),'empty Middagar');}
// The four tabs fit: Roboto Medium is at most 0.62 em per letter on average.
for(const [vw,lang] of [[320,'sv'],[360,'sv'],[412,'sv'],[320,'en'],[360,'en']]){const font=Math.min(13,Math.max(11,vw*0.034));
 const S2=await import(pathToFileURL(path.join(dir,'strings.js')));const tabs=Object.values(S2.NAV_STRINGS[lang]);
 const need=tabs.reduce((w,x)=>w+x.length*font*0.58+8,0)+3*2+8+2;const have=vw-16;
 assert(need<=have,`tabs at ${vw}px (${lang}): ${Math.round(need)} of ${have}`);}
const btn=(root,re)=>root.all().find(n=>n.tag==='button'&&re.test(n.textContent));
// The page behind a recipe doesn't scroll, also with Handla on top.
{const locked=()=>document.documentElement.style.overflow==='hidden'&&body.style.overflow==='hidden';
 const c=document.createElement('food-planning-card');c.setConfig({});c.hass={entities:{},connection:{subscribeMessage:async(cb)=>{cb({recipes:[{uid:'x',title:'X',ingredients:['1 lök'],steps:[],categories:[],offers:{}}],kitchen:null,categories:[]});return()=>{}}},callWS:async()=>({rows:[]})};body.append(c);await tick();
 assert(!locked(),'page scrolls before');c._open('x');assert(locked(),'locked with a recipe open');
 const d=c._dialog;await btn(d,/Handla|Shop/).click();const chk=body.children.find(n=>n.tag==='food-planning-shop-check');assert(locked(),'locked with Handla on top');
 chk.remove();assert(locked(),'still locked under the recipe');d.close();assert(!locked(),'scrolls again after closing');
 c._open('x');c._open('x');c._dialog.close();assert(!locked(),'reopening leaves nothing locked');}
// Pull the recipe down to close it.
{const c=document.createElement('food-planning-card');c.setConfig({});c.hass={entities:{},connection:{subscribeMessage:async(cb)=>{cb({recipes:[{uid:'p',title:'P',ingredients:[],steps:[],categories:[],offers:{}}],kitchen:null,categories:[]});return()=>{}}}};body.append(c);await tick();
 const open=()=>{c._open('p');const d=c._dialog;const bd=d.shadowRoot.all().find(n=>n._cls.has('backdrop'));bd.scrollTop=0;return {d,bd,panel:bd.children.find(n=>n._cls.has('panel'))}};
 const touch=async(bd,type,y,at,n=1)=>{let prevented=false;for(const f of bd.listeners[type]||[])f({touches:Array.from({length:type==='touchend'?0:n},()=>({clientY:y})),timeStamp:at,preventDefault(){prevented=true}});return prevented};
 const pull=async(bd,ys,step=50,n=1)=>{await touch(bd,'touchstart',ys[0],0,n);let p=false;for(let i=1;i<ys.length;i++)p=await touch(bd,'touchmove',ys[i],i*step,n)||p;await touch(bd,'touchend',0,ys.length*step);return p};
 let {d,bd,panel}=open();
 // Slowly, or it would be a flick.
 await touch(bd,'touchstart',100,0);await touch(bd,'touchmove',140,200);const p1=await touch(bd,'touchmove',200,400);
 assert(p1&&panel.style.transform==='translateY(100px)','the view follows the finger: '+panel.style.transform);await touch(bd,'touchend',0,600);
 await new Promise(r=>setTimeout(r,250));assert(c._dialog===d&&panel.style.transform==='','a short slow pull snaps back');
 await pull(bd,[100,200,300,400]);await new Promise(r=>setTimeout(r,250));assert(c._dialog===null,'a long pull closes');
 ({d,bd,panel}=open());await pull(bd,[100,110,150],20);await new Promise(r=>setTimeout(r,250));assert(c._dialog===null,'a quick flick closes');
 ({d,bd,panel}=open());bd.scrollTop=300;const p2=await pull(bd,[100,300,500]);await new Promise(r=>setTimeout(r,250));assert(c._dialog===d&&!p2,'scrolled down: it just scrolls');
 bd.scrollTop=0;const p3=await pull(bd,[300,200,100]);assert(c._dialog===d&&!p3,'scrolling up is left alone');
 await pull(bd,[100,300,500],50,2);await new Promise(r=>setTimeout(r,250));assert(c._dialog===d,'two fingers are left alone (zoom)');
 d._editing=true;d._render();({bd}={bd:d.shadowRoot.all().find(n=>n._cls.has('backdrop'))});bd.scrollTop=0;await pull(bd,[100,300,500]);await new Promise(r=>setTimeout(r,250));assert(c._dialog===d,'not while editing');
 d._editing=false;d.close();}
// Opens on the recipes, or the last tab while there's something to buy.
for(const [state,expect] of [['0',null],['3','/dashboard-mat/inkopslista'],[undefined,null]]){
 ls.set('food_planning.last_view:/dashboard-mat','inkopslista');let went=null;window.location.pathname='/dashboard-mat/recept';window.history.replaceState=(a,b,p)=>{went=p};
 const n=document.createElement('food-planning-nav');n.setConfig({active:'recept'});n.hass={entities:{},connection:{subscribeMessage:async()=>()=>{}},states:state?{'todo.food_planning_shopping_list':{state}}:{}};body.append(n);
 assert(went===expect,'opens on '+went+' with '+state+' to buy');
 const m=document.createElement('food-planning-nav');m.setConfig({active:'recept'});if(expect)body.append(m);
}
// A failing subscription isn't retried on every state change.
{let n=0;const e=document.createElement('food-planning-card');e.setConfig({});const hass={entities:{},connection:{subscribeMessage:async()=>{n++;throw Error('x')}}};body.append(e);for(let i=0;i<20;i++){e.hass=hass;await tick()}assert(n===1,'one attempt, got '+n);}
process.exit();
