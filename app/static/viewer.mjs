// Bounded STL preview, entirely in the browser. No third-party runtime or uploaded geometry.
export function parseSTL(buffer){
 if(buffer.byteLength>64*1024*1024)throw Error('Ce STL est trop volumineux pour l’aperçu. Tu peux le télécharger.');
 const bytes=new DataView(buffer),positions=[],minimum=[Infinity,Infinity,Infinity],maximum=[-Infinity,-Infinity,-Infinity];
 const add=v=>{if(!v.every(Number.isFinite)||v.some(n=>Math.abs(n)>1e8))throw Error('Coordonnées STL incorrectes.');positions.push(...v);v.forEach((n,i)=>{minimum[i]=Math.min(minimum[i],n);maximum[i]=Math.max(maximum[i],n);});};
 let triangles=0;
 if(buffer.byteLength>=84&&(triangles=bytes.getUint32(80,true))>0&&84+triangles*50<=buffer.byteLength){
  const stride=Math.max(1,Math.ceil(triangles/120000));
  for(let i=0;i<triangles;i+=stride){const base=84+i*50+12;for(let j=0;j<3;j++)add([0,1,2].map(k=>bytes.getFloat32(base+j*12+k*4,true)));}
 }else{
  const text=new TextDecoder().decode(buffer),pattern=/\bvertex\s+([-+\d.eE]+)\s+([-+\d.eE]+)\s+([-+\d.eE]+)/g;let match,count=0;
  while((match=pattern.exec(text))){if(++count>360000)throw Error('Ce STL contient trop de faces pour cet aperçu.');add(match.slice(1).map(Number));}
  if(count%3)throw Error('STL incomplet.');triangles=count/3;
 }
 if(!positions.length||positions.length%9)throw Error('Aucune face STL lisible.');
 const center=minimum.map((n,i)=>(n+maximum[i])/2),extent=Math.max(...maximum.map((n,i)=>n-minimum[i]));
 if(!extent)throw Error('Le modèle ne contient pas de volume visible.');
 const output=new Float32Array(positions.length*2);let out=0;
 for(let p=0;p<positions.length;p+=9){
  const vertices=[0,3,6].map(o=>[0,1,2].map(k=>(positions[p+o+k]-center[k])/extent*2));
  const a=vertices[1].map((n,k)=>n-vertices[0][k]),b=vertices[2].map((n,k)=>n-vertices[0][k]);
  let normal=[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],norm=Math.hypot(...normal)||1;
  normal=normal.map(n=>n/norm);
  for(const vertex of vertices){output.set(vertex,out);out+=3;output.set(normal,out);out+=3;}
 }
 return {data:output,count:output.length/6,triangles,dimensions:maximum.map((n,i)=>n-minimum[i])};
}

export class STLViewer{
 constructor(canvas,buffer){
  this.canvas=canvas;this.mesh=parseSTL(buffer);this.x=-.65;this.z=.6;this.zoom=1;this.abort=new AbortController();
  const gl=this.gl=canvas.getContext('webgl',{alpha:false,antialias:true});if(!gl)throw Error('L’aperçu 3D nécessite WebGL dans ton navigateur.');
  const shader=(type,source)=>{const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error('Aperçu 3D indisponible.');return s;};
  const vertex=shader(gl.VERTEX_SHADER,'attribute vec3 position;attribute vec3 normal;uniform mat4 matrix;uniform mat3 rotation;varying vec3 n;void main(){n=rotation*normal;gl_Position=matrix*vec4(position,1.0);}');
  const fragment=shader(gl.FRAGMENT_SHADER,'precision mediump float;varying vec3 n;void main(){float l=.38+.62*abs(dot(normalize(n),normalize(vec3(.3,.5,1.))));gl_FragColor=vec4(vec3(.24,.49,.78)*l,1.);}');
  const program=this.program=gl.createProgram();gl.attachShader(program,vertex);gl.attachShader(program,fragment);gl.linkProgram(program);gl.deleteShader(vertex);gl.deleteShader(fragment);gl.useProgram(program);
  this.buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);gl.bufferData(gl.ARRAY_BUFFER,this.mesh.data,gl.STATIC_DRAW);
  for(const [name,offset]of [['position',0],['normal',12]]){const location=gl.getAttribLocation(program,name);gl.enableVertexAttribArray(location);gl.vertexAttribPointer(location,3,gl.FLOAT,false,24,offset);}
  this.matrix=gl.getUniformLocation(program,'matrix');this.rotation=gl.getUniformLocation(program,'rotation');gl.enable(gl.DEPTH_TEST);
  const opts={signal:this.abort.signal};let previous=null;
  canvas.addEventListener('pointerdown',event=>{previous=[event.clientX,event.clientY];canvas.setPointerCapture(event.pointerId);},opts);
  canvas.addEventListener('pointermove',event=>{if(!previous)return;this.z+=(event.clientX-previous[0])*.009;this.x+=(event.clientY-previous[1])*.009;previous=[event.clientX,event.clientY];this.draw();},opts);
  canvas.addEventListener('pointerup',()=>previous=null,opts);canvas.addEventListener('pointercancel',()=>previous=null,opts);
  canvas.addEventListener('wheel',event=>{event.preventDefault();this.zoom=Math.max(.4,Math.min(3.5,this.zoom*Math.exp(-event.deltaY*.001)));this.draw();},{...opts,passive:false});
  this.resize=new ResizeObserver(()=>this.draw());this.resize.observe(canvas);this.draw();
 }
 draw(){
  const gl=this.gl,c=this.canvas,dpr=Math.min(devicePixelRatio||1,2);c.width=Math.round(c.clientWidth*dpr);c.height=Math.round(c.clientHeight*dpr);if(!c.width||!c.height)return;
  gl.viewport(0,0,c.width,c.height);const dark=matchMedia('(prefers-color-scheme:dark)').matches;gl.clearColor(...(dark?[.125,.15,.19,1]:[.968,.973,.98,1]));gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  const sx=Math.sin(this.x),cx=Math.cos(this.x),sz=Math.sin(this.z),cz=Math.cos(this.z),scale=.63*this.zoom,aspect=c.width/c.height;
  const r=[cz,cx*sz,sx*sz,-sz,cx*cz,sx*cz,0,-sx,cx];
  gl.uniformMatrix3fv(this.rotation,false,new Float32Array(r));
  gl.uniformMatrix4fv(this.matrix,false,new Float32Array([r[0]*scale/aspect,r[1]*scale,-r[2]*.2,0,r[3]*scale/aspect,r[4]*scale,-r[5]*.2,0,r[6]*scale/aspect,r[7]*scale,-r[8]*.2,0,0,0,0,1]));
  gl.drawArrays(gl.TRIANGLES,0,this.mesh.count);
 }
 dispose(){this.abort.abort();this.resize.disconnect();this.gl.deleteBuffer(this.buffer);this.gl.deleteProgram(this.program);}
}
