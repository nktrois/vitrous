import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

// Execute the real refresh and polling functions against a changing local API.
const source=readFileSync(new URL('../app/static/application.mjs',import.meta.url),'utf8');
const library=source.slice(source.indexOf('async function refreshLibrary('),source.indexOf('async function loadPage('));
const poll=source.slice(source.indexOf('async function poll('),source.indexOf("document.addEventListener('visibilitychange'"));
assert.ok(library.startsWith('async function refreshLibrary('));
assert.ok(poll.startsWith('async function poll('));
const state={files:[{id:'one',title:'Original'}],parts:[],filter:'all',modal:false,renders:0,requests:[],delay:null};
const ctx={page:'files',files:[],parts:[],part:'selected-part',status:{}};
const document={hidden:false};
const sandbox=vm.createContext({ctx,document,JSON,
 $:selector=>selector==='#file-filter'?{value:state.filter}:{open:state.modal},
 api:async path=>{state.requests.push(path);return path==='/api/parts'?{parts:state.parts}:{files:await(state.pending||state.files)};},
 renderFiles:()=>state.renders++,refresh:async()=>{},renderOverview:()=>{},renderHeader:()=>{},toast:()=>{},
 statusView:()=>({active:false}),clearTimeout:()=>{},setTimeout:(_fn,delay)=>{state.delay=delay;return 1;}});
vm.runInContext('let libraryRequest=0,polling=false,pollTimer=null;\n'+library+'\n'+poll,sandbox);

await sandbox.poll();
assert.equal(ctx.files.length,1);
assert.equal(state.renders,1);
assert.equal(state.delay,5000);
state.files=[...state.files,{id:'two',title:'Imported through MCP'}];
await sandbox.poll();
assert.equal(ctx.files.length,2,'An external import must appear without navigation.');
assert.equal(state.renders,2);
await sandbox.poll();
assert.equal(state.renders,2,'Unchanged data must not replace the file cards.');
assert.equal(ctx.part,'selected-part');

state.files=[{id:'one',title:'Renamed elsewhere'},state.files[1]];
await sandbox.poll();
assert.equal(ctx.files[0].title,'Renamed elsewhere','Same-count metadata changes must be refreshed.');
const requestCount=state.requests.length;
document.hidden=true;
await sandbox.poll();
document.hidden=false;state.modal=true;
await sandbox.poll();
assert.equal(state.requests.length,requestCount,'Background tabs and open dialogs must not refresh the library.');
state.modal=false;
await sandbox.poll();
assert.ok(state.requests.length>requestCount);

let release;
state.pending=new Promise(resolve=>{release=resolve;});
const stale=sandbox.refreshLibrary(false);
state.filter='trash';
release([{id:'stale'}]);
await stale;
assert.notEqual(ctx.files[0].id,'stale','A response for the old filter must be discarded.');
state.pending=null;state.files=[{id:'removed',deleted:1}];
await sandbox.refreshLibrary(true);
assert.equal(ctx.files[0].id,'removed');
assert.ok(state.requests.includes('/api/files?trash=1'));

state.filter='all';
let releaseOlder;
state.pending=new Promise(resolve=>{releaseOlder=resolve;});
const older=sandbox.refreshLibrary(false);
state.pending=null;state.files=[{id:'latest'}];
await sandbox.refreshLibrary(true);
releaseOlder([{id:'older'}]);
await older;
assert.equal(ctx.files[0].id,'latest','A slower request must not replace the latest library.');
ctx.page='overview';
const beforeOtherPage=state.requests.length;
await sandbox.poll();
assert.equal(state.requests.length,beforeOtherPage);
console.log('Library refresh scenarios passed: external imports, metadata, filters, dialogs, visibility and response ordering.');
