import {STRIDE} from './replay-core.mjs';
// Local WebGL line renderer. Colors encode estimated deposition age in seconds.
export class ReplayViewer{
 constructor(canvas,model,onSelect=()=>{}){
  this.canvas=canvas;this.model=model;this.onSelect=onSelect;this.x=-1.05;this.z=.5;this.zoom=1;this.at=model.totalSeconds;this.age=120;this.selection=null;this.abort=new AbortController();
  this.center=model.bounds[0].map((value,i)=>(value+model.bounds[1][i])/2);this.extent=Math.max(1,...model.bounds[1].map((value,i)=>value-model.bounds[0][i]));
  const gl=this.gl=canvas.getContext('webgl',{alpha:false,antialias:true});if(!gl)throw Error('WebGL indisponible. Les courbes et les couches restent consultables.');
  const shader=(type,source)=>{const shader=gl.createShader(type);gl.shaderSource(shader,source);gl.compileShader(shader);if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error('Vue 3D indisponible.');return shader;};
  const vertex=shader(gl.VERTEX_SHADER,'attribute vec3 position;attribute float deposited;uniform mat4 matrix;varying float t;void main(){gl_Position=matrix*vec4(position,1.);t=deposited;}');
  const fragment=shader(gl.FRAGMENT_SHADER,'precision mediump float;varying float t;uniform float cursor;uniform float windowAge;void main(){if(t>cursor)discard;float u=clamp((cursor-t)/windowAge,0.,1.);vec3 hot=vec3(.98,.38,.16);vec3 cold=vec3(.13,.55,.76);gl_FragColor=vec4(mix(hot,cold,u),1.);}');
  this.program=gl.createProgram();gl.attachShader(this.program,vertex);gl.attachShader(this.program,fragment);gl.linkProgram(this.program);gl.deleteShader(vertex);gl.deleteShader(fragment);
  if(!gl.getProgramParameter(this.program,gl.LINK_STATUS))throw Error('Vue 3D indisponible.');
  gl.useProgram(this.program);const count=model.segments.length/STRIDE,data=new Float32Array(count*8);
  for(let index=0;index<count;index++)for(let end=0;end<2;end++){const source=index*STRIDE,target=index*8+end*4;for(let k=0;k<3;k++)data[target+k]=(model.segments[source+end*3+k]-this.center[k])/this.extent*2;data[target+3]=model.segments[source+7];}
  this.buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);gl.bufferData(gl.ARRAY_BUFFER,data,gl.STATIC_DRAW);
  const pos=gl.getAttribLocation(this.program,'position'),time=gl.getAttribLocation(this.program,'deposited');gl.enableVertexAttribArray(pos);gl.vertexAttribPointer(pos,3,gl.FLOAT,false,16,0);gl.enableVertexAttribArray(time);gl.vertexAttribPointer(time,1,gl.FLOAT,false,16,12);
  this.matrix=gl.getUniformLocation(this.program,'matrix');this.cursor=gl.getUniformLocation(this.program,'cursor');this.windowAge=gl.getUniformLocation(this.program,'windowAge');gl.enable(gl.DEPTH_TEST);
  const options={signal:this.abort.signal};let previous=null,down=null;
  canvas.addEventListener('pointerdown',event=>{previous=down=[event.clientX,event.clientY];canvas.setPointerCapture(event.pointerId);},options);
  canvas.addEventListener('pointermove',event=>{if(!previous)return;this.z+=(event.clientX-previous[0])*.008;this.x+=(event.clientY-previous[1])*.008;previous=[event.clientX,event.clientY];this.draw();},options);
  canvas.addEventListener('pointerup',event=>{if(down&&Math.hypot(event.clientX-down[0],event.clientY-down[1])<5)this.pick(event.clientX,event.clientY);previous=down=null;},options);
  canvas.addEventListener('pointercancel',()=>previous=down=null,options);
  canvas.addEventListener('wheel',event=>{event.preventDefault();this.zoom=Math.max(.35,Math.min(5,this.zoom*Math.exp(-event.deltaY*.001)));this.draw();},{...options,passive:false});
  canvas.addEventListener('keydown',event=>{const keys=['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','+','=','-','Home'];if(!keys.includes(event.key))return;event.preventDefault();if(event.key==='ArrowLeft')this.z-=.12;if(event.key==='ArrowRight')this.z+=.12;if(event.key==='ArrowUp')this.x-=.12;if(event.key==='ArrowDown')this.x+=.12;if(['+','='].includes(event.key))this.zoom=Math.min(5,this.zoom*1.1);if(event.key==='-')this.zoom=Math.max(.35,this.zoom/1.1);if(event.key==='Home'){this.x=-1.05;this.z=.5;this.zoom=1;}this.draw();},options);
  canvas.addEventListener('webglcontextlost',event=>{event.preventDefault();this.lost=true;},options);
  this.resize=new ResizeObserver(()=>this.draw());this.resize.observe(canvas);this.draw();
 }
 transform(){const sx=Math.sin(this.x),cx=Math.cos(this.x),sz=Math.sin(this.z),cz=Math.cos(this.z),r=[cz,cx*sz,sx*sz,-sz,cx*cz,sx*cz,0,-sx,cx],scale=.75*this.zoom,aspect=this.canvas.clientWidth/Math.max(1,this.canvas.clientHeight);return [r[0]*scale/aspect,r[1]*scale,-r[2]*.25,0,r[3]*scale/aspect,r[4]*scale,-r[5]*.25,0,r[6]*scale/aspect,r[7]*scale,-r[8]*.25,0,0,0,0,1];}
 draw(){
  if(this.lost)return;const gl=this.gl,c=this.canvas,dpr=Math.min(globalThis.devicePixelRatio||1,2);const width=Math.round(c.clientWidth*dpr),height=Math.round(c.clientHeight*dpr);if(c.width!==width)c.width=width;if(c.height!==height)c.height=height;if(!c.width||!c.height)return;
  gl.viewport(0,0,c.width,c.height);const dark=document.documentElement.dataset.theme==='dark'||!document.documentElement.dataset.theme&&matchMedia('(prefers-color-scheme:dark)').matches;
  gl.clearColor(...(dark?[.07,.09,.12,1]:[.97,.98,.99,1]));gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.useProgram(this.program);
  gl.uniformMatrix4fv(this.matrix,false,new Float32Array(this.transform()));gl.uniform1f(this.cursor,this.at);gl.uniform1f(this.windowAge,this.age);gl.drawArrays(gl.LINES,0,this.model.segments.length/STRIDE*2);
 }
 seek(at,age=120){this.at=at;this.age=age;this.draw();}
 pick(clientX,clientY){
  const rect=this.canvas.getBoundingClientRect(),matrix=this.transform(),mouse=[clientX-rect.left,clientY-rect.top];let best=null,distance=15;
  const project=point=>{const p=point.map((value,i)=>(value-this.center[i])/this.extent*2);return [(1+matrix[0]*p[0]+matrix[4]*p[1]+matrix[8]*p[2])*rect.width/2,(1-matrix[1]*p[0]-matrix[5]*p[1]-matrix[9]*p[2])*rect.height/2];};
  for(let base=0;base<this.model.segments.length;base+=STRIDE){const row=this.model.segments.subarray(base,base+STRIDE);if(row[7]>this.at)continue;const a=project([...row.subarray(0,3)]),b=project([...row.subarray(3,6)]),dx=b[0]-a[0],dy=b[1]-a[1],fraction=Math.max(0,Math.min(1,((mouse[0]-a[0])*dx+(mouse[1]-a[1])*dy)/(dx*dx+dy*dy||1))),d=Math.hypot(mouse[0]-a[0]-fraction*dx,mouse[1]-a[1]-fraction*dy);if(d<distance){distance=d;best={layer:row[8],tool:row[9]+1,deposited:row[7],age:Math.max(0,this.at-row[7]),position:[...row.subarray(3,6)]};}}
  this.selection=best;this.onSelect(best);
 }
 dispose(){this.abort.abort();this.resize.disconnect();this.gl.deleteBuffer(this.buffer);this.gl.deleteProgram(this.program);}
}

// Small gallery previews use one worker at a time and bounded 2D geometry,
// without creating a WebGL context for every card or reading camera frames.
export function previewGeometry(model,maximum=10000){
 const source=model.segments,step=Math.max(1,Math.ceil(source.length/STRIDE/maximum)),points=[];
 const center=model.bounds[0].map((v,i)=>(v+model.bounds[1][i])/2);
 const project=offset=>{const x=source[offset]-center[0],y=source[offset+1]-center[1],z=source[offset+2]-center[2];return [.85*x-.53*y,.28*x+.45*y-.85*z];};
 let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
 for(let b=0;b<source.length;b+=STRIDE*step){
  let end=b;
  // Merge only consecutive, connected strokes of the same layer and tool.
  // Decimated parser gaps, travel and tool changes are never bridged.
  for(let next=b+STRIDE;next<Math.min(source.length,b+STRIDE*step);next+=STRIDE){if(source[next+8]!==source[b+8]||source[next+9]!==source[b+9]||[0,1,2].some(k=>Math.abs(source[end+3+k]-source[next+k])>.001))break;end=next;}
  const a=project(b),z=project(end+3);points.push(...a,...z,source[end+7]);for(const p of [a,z]){minX=Math.min(minX,p[0]);maxX=Math.max(maxX,p[0]);minY=Math.min(minY,p[1]);maxY=Math.max(maxY,p[1]);}
 }
 const scale=Math.min(300/Math.max(1,maxX-minX),170/Math.max(1,maxY-minY));
 for(let b=0;b<points.length;b+=5)for(const k of [0,2]){points[b+k]=180+(points[b+k]-(minX+maxX)/2)*scale;points[b+k+1]=110+(points[b+k+1]-(minY+maxY)/2)*scale;}
 return {points:new Float32Array(points),seconds:model.totalSeconds,layers:model.layers.length};
}

export class ReplayGallery{
 constructor(root,api){
  this.root=root;this.api=api;this.cache=new Map();this.links=new Map();this.pending=[];this.visible=new Set();this.enabled=true;this.active=false;this.generation=0;
  this.motion=matchMedia('(prefers-reduced-motion: reduce)');
  this.onVisibility=()=>{if(document.hidden)this.suspend();else if(this.active)this.sync();};
  document.addEventListener('visibilitychange',this.onVisibility);
 }
 sync(){
  this.active=true;
  const buttons=new Set(this.root.querySelectorAll('[data-replay-preview]'));
  for(const node of this.visible)if(!buttons.has(node)){this.visible.delete(node);this.observer?.unobserve(node);}
  this.pending=this.pending.filter(node=>buttons.has(node));
  if(document.hidden)return;
  this.observe();for(const node of buttons){this.observer?.observe(node);if(!this.observer)this.enter(node);}
  this.schedule();
 }
 observe(){
  if(!this.observer&&typeof IntersectionObserver!=='undefined')this.observer=new IntersectionObserver(entries=>{for(const entry of entries){if(entry.isIntersecting)this.enter(entry.target);else{this.visible.delete(entry.target);this.pending=this.pending.filter(n=>n!==entry.target);}}this.schedule();},{threshold:.05});
 }
 enter(node){
  this.visible.add(node);
  if(navigator.connection?.saveData){node.querySelector('[data-preview-note]').textContent='Ouvrir la relecture 3D';return;}
  const key=this.links.get(node.dataset.replayPreview),geometry=this.cache.get(key);
  if(geometry){this.touch(key,geometry);node._preview=geometry;this.draw(node,geometry.seconds);}
  else if(!node._preview&&!node._failed&&!this.pending.includes(node)&&this.loading!==node)this.pending.push(node);
  this.drain();
 }
 touch(key,geometry){this.cache.delete(key);this.cache.set(key,geometry);while(this.cache.size>12)this.cache.delete(this.cache.keys().next().value);}
 async drain(){
  if(!this.active||document.hidden||this.loading||!this.pending.length)return;
  const node=this.pending.shift();if(!this.visible.has(node)||!node.isConnected){this.drain();return;}
  const generation=this.generation;this.loading=node;const valid=()=>this.active&&generation===this.generation&&node.isConnected;
  try{
   const jid=node.dataset.replayPreview;if(!/^[a-f0-9]{32}$/.test(jid))throw Error('Impression non disponible.');
   let fid=this.links.get(jid);
   if(!fid){const data=await this.api('/api/replay/job/'+jid);if(!valid())return;if(!data.file?.info?.sliced||data.file.deleted||!/^[a-f0-9]{32}$/.test(data.file.id))throw Error('Trajet non disponible · ouvrir les mesures');fid=data.file.id;this.links.set(jid,fid);while(this.links.size>300)this.links.delete(this.links.keys().next().value);}
   let geometry=this.cache.get(fid);
   if(!geometry){
    const model=await new Promise((resolve,reject)=>{
     const worker=this.worker=new Worker(new URL('./replay-worker.mjs',import.meta.url),{type:'module'});
     this.reject=reject;this.timeout=setTimeout(()=>reject(Error('Aperçu interrompu · ouvrir la relecture')),45000);
     worker.onmessage=event=>{if(event.data.model)resolve(event.data.model);else if(event.data.error)reject(Error('Trajet non disponible · ouvrir les mesures'));};
     worker.onerror=()=>reject(Error('Aperçu indisponible · ouvrir la relecture'));
     worker.postMessage({url:'/api/replay/file/'+fid+'/gcode'});
    });
    if(!valid())return;geometry=previewGeometry(model);this.touch(fid,geometry);
   }
   if(valid()){node._preview=geometry;this.draw(node,geometry.seconds);this.schedule();}
  }catch(error){if(valid()){node._failed=true;node.querySelector('[data-preview-note]').textContent=error.message;}}
  finally{if(generation===this.generation){clearTimeout(this.timeout);this.worker?.terminate();this.worker=null;this.reject=null;this.loading=null;this.drain();}}
 }
 draw(node,at){
  const model=node._preview;if(!model)return;
  const canvas=node.querySelector('canvas'),context=canvas.getContext('2d');if(!context){node._failed=true;node.querySelector('[data-preview-note]').textContent='Ouvrir la relecture 3D';return;}
  canvas.width=360;canvas.height=220;context.fillStyle='#111c28';context.fillRect(0,0,360,220);
  context.strokeStyle='#263747';context.lineWidth=.6;context.beginPath();for(let x=45;x<340;x+=35){context.moveTo(x,198);context.lineTo(x+40,168);}context.moveTo(40,198);context.lineTo(335,198);context.stroke();
  const colors=['#fa7139','#d87c52','#ae856c','#818d87','#5594a0','#329abd'],points=model.points;
  for(let bucket=5;bucket>=0;bucket--){context.strokeStyle=colors[bucket];context.lineWidth=1.1;context.beginPath();for(let b=0;b<points.length;b+=5){if(points[b+4]>at||Math.min(5,Math.floor(Math.max(0,at-points[b+4])/120*6))!==bucket)continue;context.moveTo(points[b],points[b+1]);context.lineTo(points[b+2],points[b+3]);}context.stroke();}
  node.querySelector('[data-preview-note]').textContent=`${model.layers} couches · dépôt estimé`;
 }
 schedule(){
  if(this.frame||!this.active||!this.enabled||this.motion.matches||document.hidden||!this.visible.size)return;
  this.frame=requestAnimationFrame(time=>{this.frame=null;if(time-(this.lastFrame||0)>120){this.lastFrame=time;for(const node of [...this.visible].slice(0,4))if(node._preview)this.draw(node,node._preview.seconds*Math.min(1,(time%14000)/11000));}this.schedule();});
 }
 toggle(){this.enabled=!this.enabled;if(this.enabled)this.schedule();else{cancelAnimationFrame(this.frame);this.frame=null;for(const node of this.visible)if(node._preview)this.draw(node,node._preview.seconds);}return this.enabled;}
 suspend(){
  this.generation++;cancelAnimationFrame(this.frame);this.frame=null;clearTimeout(this.timeout);this.observer?.disconnect();this.observer=null;this.visible.clear();this.pending=[];this.worker?.terminate();this.worker=null;this.reject?.(Error('Aperçu suspendu'));this.reject=null;this.loading=null;
 }
 hide(){this.active=false;this.suspend();}
}
