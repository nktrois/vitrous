import assert from 'node:assert/strict';
import './test_library_refresh.mjs';
import './test_widget_protocol.mjs';
import {statusView} from '../app/static/view-model.mjs';
import {alignLayer} from '../app/static/replay-core.mjs';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const base={configured:true,connected:true,camera_configured:true,age_seconds:1,state:{state:'ready',file:''}};
assert.equal(statusView(base).ready,true);
const locked=statusView({...base,pending_launch:{id:'a'.repeat(32)}});
assert.equal(locked.ready,false);assert.equal(locked.online,true);assert.equal(locked.cameraReady,true);
assert.equal(locked.label,'Lancement à vérifier');
const active=statusView({...base,pending_launch:{id:'a'.repeat(32)},state:{state:'printing',file:'synthetic.3mf'}});
assert.equal(active.active,true);assert.equal(active.label,'En impression');
assert.equal(statusView({...base,age_seconds:99}).ready,false);
const model={layers:[{number:1,start:0,end:10},{number:2,start:10,end:20},{number:3,start:20,end:40}]};
const sample=(extra)=>[{at:100,connected:true,layer:2,layers:3,progress:.5,...extra}];
assert.equal(alignLayer(model,sample({}),100).layer,2);
const byProgress=alignLayer(model,sample({layer:160,layers:300}),100);
assert.equal(byProgress.layer,null);assert.equal(byProgress.time,20);
assert.equal(alignLayer(model,sample({layer:null,progress:undefined}),100),null);
assert.equal(alignLayer(model,sample({connected:false}),100),null);
// Every French string the code can show has an English translation.
const sandbox={self:{}};vm.runInNewContext(readFileSync(new URL('../app/static/i18n-en.js',import.meta.url),'utf8'),sandbox);
const english=sandbox.self.VITROUS_EN,keys=JSON.parse(readFileSync(new URL('./i18n-keys.json',import.meta.url),'utf8'));
const missing=keys.filter(key=>!(key in english));
assert.deepEqual(missing,[],'Missing English translations: '+missing.slice(0,10).join(' | '));
for(const [key,value] of Object.entries(english)){
 const french=new Set(key.match(/\{\d+\}/g)||[]);
 // English may drop a French agreement ending, never invent a value.
 for(const hole of value.match(/\{\d+\}/g)||[])assert.ok(french.has(hole),'Unknown placeholder '+hole+' in: '+key);
}
console.log(`12 UI and replay checks passed; ${keys.length} strings translated.`);
