import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../app/static/widget.js',import.meta.url),'utf8');
const report=source.slice(source.indexOf('function report(){'),source.indexOf('function cameraStop(){'));
const handler=source.split('\n').find(line=>line.includes("window.addEventListener('message'"));
assert.ok(report.startsWith('function report(){'));
assert.ok(handler);
const messages=[],parent={},listeners={};
let synchronizations=0;
parent.postMessage=(message,origin)=>messages.push({message,origin});
const context=vm.createContext({embedded:true,PARENT:'https://dashboard.invalid',heightFrame:0,parentVisible:false,
 view:{phase:'active',active:true,progress:.4},window:{parent,addEventListener:(type,callback)=>{listeners[type]=callback;}},
 $:()=>({getBoundingClientRect:()=>({height:312.4})}),cameraSync:()=>synchronizations++,
 requestAnimationFrame:callback=>{callback();return 1;},cancelAnimationFrame:()=>{}});
vm.runInContext(report+'\n'+handler,context);
context.report();
assert.equal(messages[0].message.type,'print-overview');
assert.equal(messages[0].message.active,true);
assert.equal(messages[0].message.height,313);
assert.equal(messages[0].origin,'https://dashboard.invalid');
const event={origin:'https://dashboard.invalid',source:parent,data:{type:'print-visibility',visible:true}};
listeners.message({...event,origin:'https://other.invalid'});
listeners.message({...event,source:{}});
listeners.message({...event,data:{type:'print-visibility',visible:'true'}});
assert.equal(synchronizations,0,'Reject visibility commands from another origin/source or with an invalid value.');
listeners.message(event);
assert.equal(synchronizations,1);
assert.equal(vm.runInContext('parentVisible',context),true);
console.log('Widget protocol checks passed: active overview and authenticated parent visibility handshake.');
