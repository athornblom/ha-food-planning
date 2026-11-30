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
const document={createElement:t=>{const C=reg.get(t);const n=C?new C():new N(t);n.tag=t;return n},createTextNode:t=>Object.assign(new N('#t'),{_t:t}),body,addEventListener(){},removeEventListener(){},visibilityState:'visible'};
const ls=new Map();
Object.assign(globalThis,{HTMLElement:N,Node:N,document,customElements:{get:n=>reg.get(n),define:(n,c)=>{if(reg.has(n))throw Error('dup');reg.set(n,c)}},localStorage:{getItem(){return null},setItem(){}},CustomEvent:class{}});
globalThis.window={location:{pathname:'/dashboard-mat/recept'},history:{replaceState(){}},dispatchEvent(){},localStorage:{getItem:k=>ls.get(k)??null,setItem:(k,v)=>ls.set(k,v)}};
// Home Assistant loads them as modules; Node needs to be told.
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'fp-'));const from=new URL('../../custom_components/food_planning/frontend/',import.meta.url);
fs.writeFileSync(path.join(dir,'package.json'),'{"type":"module"}');
for(const f of fs.readdirSync(from))fs.copyFileSync(new URL(f,from),path.join(dir,f));
await import(pathToFileURL(path.join(dir,'main.js')));
const assert=(c,m)=>{if(!c){console.log('FAIL',m);process.exitCode=1}else console.log('ok',m)};
const tick=()=>new Promise(r=>setTimeout(r,5));
for(const lang of['sv','en']){
 const calls=[];const subs={};
 const rec={uid:'r1',title:'Sås',ingredients:['500 g färs','salt'],steps:['Sjud 10 min.'],staples:['salt'],on_list:1,categories:['Middag'],total_minutes:20,offers:{},servings:'4',notes:'x'};
 const rows=[{key:'färs',text:'800 g färs',texts:['500 g färs','300 g färs'],recipes:['Sås'],staple:false,on_list:false,optional:false},{key:'olja',text:'olja',texts:['olja'],recipes:['Sås'],staple:false,on_list:false,optional:false},{key:'mjölk',text:'mjölk',texts:['mjölk'],recipes:['Sås'],staple:false,on_list:true,optional:false},{key:'salt',text:'salt',texts:['salt'],recipes:['Sås'],staple:true,on_list:false,optional:true}];
 const hass={entities:{a:{platform:'food_planning',translation_key:'shopping_list',entity_id:'todo.x'},b:{platform:'food_planning',translation_key:'offers_source'}},callWS:async m=>{calls.push(m);if(m.type.endsWith('week/shopping'))return{rows:rows.map(r=>({...r}))};if(m.action==='shop')return{added:m.products.length};return{response:{added:1}}},connection:{subscribeMessage:async(cb,m)=>{(subs[m.type]??=[]).push(cb);return()=>{}}}};
 const mk=(tag,cfg)=>{const e=document.createElement(tag);e.setConfig({language:lang,...cfg});e.hass=hass;body.append(e);return e};
 const S=reg.get('ll-strategy-dashboard-food-planning');const dash=await S.generate({language:lang},hass);
 assert(dash.views.map(v=>v.path).join()==='veckan,inkopslista,recept,erbjudanden',lang+' views '+dash.views.map(v=>v.path));
 for(const v of dash.views)for(const c of v.sections[0].cards){assert(reg.has(c.type.replace('custom:','')),lang+' card exists '+c.type);mk(c.type.replace('custom:',''),c)}
 const DATA={recipes:[rec],week:{week:'2026-W49',dinners:[{recipe_uid:'r1',title:'Sås',reason:'Snabb',cooked:false,total_minutes:20}]},weekly_enabled:true,offers_enabled:true,categories:['Middag'],category_descriptions:{}};
 const card=mk('food-planning-card',{});await tick();
 for(const cb of subs['food_planning/recipes/subscribe'])cb(DATA);
 const wk=mk('food-planning-week-card',{});await tick();
 for(const cb of subs['food_planning/recipes/subscribe'])cb(DATA);
 const card_btn=wk.all().find(n=>n.tag==='button'&&/Handla till|Shop for/.test(n.textContent));
 assert(card_btn&&!card_btn.disabled,lang+' week shop button');
 await card_btn.click();await tick();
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
 assert(!body.children.includes(chk),lang+' dialog closed');
 card._open('r1');const d=card._dialog;
 assert([...d._selected].join()==='500 g färs',lang+' recipe preselects all but staples');
 const cooked=()=>d.all().find(n=>n.tag==='button'&&/Lagad|Cooked|Ångra lagad|Undo cooked/.test(n.textContent)&&!n.attrs['aria-label']);
 await cooked().click();assert(calls.at(-1).undo===false&&/Ångra|Undo/.test(cooked().textContent),lang+' cooked then undo shown');
 await cooked().click();assert(calls.at(-1).undo===true&&!/Ångra|Undo/.test(cooked().textContent),lang+' undone');
 d._editing=true;d._render();d._editing=false;d.close();
 const list=mk('food-planning-list-card',{list:'shopping'});await tick();
 for(const cb of subs['todo/item/subscribe'])cb({items:[{uid:'1',summary:'Mjölk',status:'needs_action'},{uid:'2',summary:'Bröd',status:'completed'}]});
 const L=list.shadowRoot.textContent;assert(!/Hemma|home/i.test(L.replace(/@media[^]*?}/g,'').replace(/[^]*\.savings[^}]*}/,'')),lang+' list has no Hemma');
 assert(list.all().some(n=>n.tag==='button'&&/Rensa|Clear/.test(n.textContent)),lang+' clear basket');
 body.children=[];
}
// Every text a card uses exists in both languages.
const S=await import(pathToFileURL(path.join(dir,'strings.js')));
for(const [name,set] of Object.entries(S)){if(typeof set!=='object')continue;assert(JSON.stringify(Object.keys(set.sv))===JSON.stringify(Object.keys(set.en)),name+' same keys in both languages');}
for(const f of fs.readdirSync(from)){if(f==='strings.js')continue;const src=fs.readFileSync(new URL(f,from),'utf8');const all=new Set(Object.values(S).filter(x=>typeof x==='object').flatMap(x=>[...Object.keys(x.sv),...Object.keys(x.sv.shopping??{})]));
 for(const m of src.matchAll(/\b(?:t|tt|this\._t|this\._o)\.([a-z]\w+)/g))if(!all.has(m[1]))assert(false,f+' uses missing text '+m[1]);}
// A failing subscription isn't retried on every state change.
{let n=0;const e=document.createElement('food-planning-card');e.setConfig({});const hass={entities:{},connection:{subscribeMessage:async()=>{n++;throw Error('x')}}};body.append(e);for(let i=0;i<20;i++){e.hass=hass;await tick()}assert(n===1,'one attempt, got '+n);}
process.exit();
