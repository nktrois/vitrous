// Geometry and deposition age are planned estimates. No thermal simulation.
export const STRIDE=11,MAX_SEGMENTS=80000,MAX_BYTES=128*1024*1024;
const finite=value=>Number.isFinite(value)&&Math.abs(value)<1e8;
export class ToolpathParser{
 constructor(limit=MAX_SEGMENTS){this.limit=limit;this.data=[];this.stride=1;this.count=0;this.preparationSegments=0;this.lines=0;this.at=0;this.xyz=[0,0,0];this.extruders=[0,0,0,0];this.debt=[0,0,0,0];this.tool=0;this.absolute=true;this.absoluteE=true;this.units=1;this.feed=1800;this.layer=0;this.explicitLayers=false;this.layerRows=[];this.bounds=[[Infinity,Infinity,Infinity],[-Infinity,-Infinity,-Infinity]];this.warnings=new Set();this.waits=0;}
 warn(value){if(this.warnings.size<20)this.warnings.add(value);}
 beginLayer(number){
  if(!this.explicitLayers){this.preparationSegments=this.count;this.count=0;this.data=[];this.stride=1;this.layerRows=[];this.bounds=[[Infinity,Infinity,Infinity],[-Infinity,-Infinity,-Infinity]];}
  this.explicitLayers=true;this.layer=Math.max(1,number);
 }
 line(raw){
  if(++this.lines>5000000||raw.length>65536)throw Error('Trajet trop complexe pour cette relecture.');
  const numbered=raw.match(/^\s*;\s*layer num\/total_layer_count:\s*(\d+)/i),indexed=raw.match(/^\s*;\s*LAYER:\s*(-?\d+)/i);
  if(numbered)this.beginLayer(Number(numbered[1]));
  else if(indexed)this.beginLayer(Number(indexed[1])+1);
  else if(/^\s*;\s*LAYER_CHANGE\b/i.test(raw))this.beginLayer(this.explicitLayers?this.layer+1:1);
  const code=raw.split(';',1)[0].replace(/\([^)]*\)/g,'').trim().toUpperCase();if(!code)return;
  const command=code.match(/^(?:N\d+\s*)?([GMT]\d+(?:\.\d+)?)/)?.[1];if(!command)return;
  const fields={};for(const field of code.matchAll(/([XYZEFIJKRSP])\s*([-+]?(?:\d*\.\d+|\d+\.?)(?:E[-+]?\d+)?)/g)){const value=Number(field[2]);if(!finite(value))throw Error('Coordonnée non finie.');fields[field[1]]=value;}
  if(command==='G90'){this.absolute=true;return;}if(command==='G91'){this.absolute=false;return;}
  if(command==='M82'){this.absoluteE=true;return;}if(command==='M83'){this.absoluteE=false;return;}
  if(command==='G20'){this.units=25.4;return;}if(command==='G21'){this.units=1;return;}
  if(/^T\d+$/.test(command)){const tool=Number(command.slice(1));if(tool>3)throw Error('Ce trajet utilise plus de quatre outils.');this.tool=tool;this.waits++;return;}
  if(command==='G92'){['X','Y','Z'].forEach((axis,i)=>{if(fields[axis]!==undefined)this.xyz[i]=fields[axis]*this.units;});if(fields.E!==undefined)this.extruders[this.tool]=fields.E*this.units;return;}
  if(command==='G4'){this.at+=Math.max(0,fields.S??((fields.P||0)/1000));return;}
  if(['G18','G19','G54','G55','G56','G57','G58','G59'].includes(command))throw Error('Repère ou plan de déplacement non pris en charge.');
  if(['M109','M190','M191','G28','G29'].includes(command)){this.waits++;return;}
  if(!['G0','G00','G1','G01','G2','G02','G3','G03'].includes(command))return;
  if(/(?:^|\s)[XYZEF]\s*[-+]?(?:NAN|INF)/.test(code))throw Error('Coordonnée non finie.');
  if(fields.F!==undefined){if(fields.F<=0||fields.F>100000)throw Error('Vitesse de déplacement non prise en charge.');this.feed=fields.F*this.units;}
  const start=this.xyz.slice(),end=start.map((value,i)=>fields['XYZ'[i]]===undefined?value:this.absolute?fields['XYZ'[i]]*this.units:value+fields['XYZ'[i]]*this.units);
  if(!end.every(value=>finite(value)&&Math.abs(value)<10000))throw Error('Trajet hors des limites de l’aperçu.');
  let amount=0;
  if(fields.E!==undefined){const value=fields.E*this.units;amount=this.absoluteE?value-this.extruders[this.tool]:value;this.extruders[this.tool]=this.absoluteE?value:this.extruders[this.tool]+value;}
  if(amount<0)this.debt[this.tool]-=amount;
  let deposited=amount;
  if(amount>0){const restored=Math.min(this.debt[this.tool],amount);this.debt[this.tool]-=restored;deposited-=restored;}
  const arc=['G2','G02','G3','G03'].includes(command);
  const points=arc?this.arc(start,end,fields,command==='G2'||command==='G02'):[end];
  let previous=start;
  for(const point of points){
   const distance=Math.hypot(...point.map((value,i)=>value-previous[i])),begin=this.at;
   this.at+=(distance>0?distance:Math.abs(amount)/points.length)/this.feed*60;
   if(!Number.isFinite(this.at)||this.at>365*86400)throw Error('Durée prévue hors limites.');
   if(deposited>1e-7&&distance>1e-7){
    if(!this.explicitLayers&&(!this.layerRows.length||point[2]>this.layerRows.at(-1).z+.015))this.layer++;
    const layer=Math.max(1,this.layer);
    let row=this.layerRows.at(-1);
    if(!row||row.number!==layer){if(row&&layer<row.number)throw Error('Ordre des couches non pris en charge.');row={number:layer,z:point[2],start:begin,end:this.at,segments:0};this.layerRows.push(row);}
    row.end=this.at;row.segments++;
    for(const vertex of [previous,point])vertex.forEach((value,i)=>{this.bounds[0][i]=Math.min(this.bounds[0][i],value);this.bounds[1][i]=Math.max(this.bounds[1][i],value);});
    this.count++;
    if(this.count%this.stride===0){this.data.push(...previous,...point,begin,this.at,layer,this.tool,this.lines);}
    if(this.data.length/STRIDE>=this.limit){let write=0;for(let read=0;read<this.data.length;read+=STRIDE*2)for(let k=0;k<STRIDE;k++)this.data[write++]=this.data[read+k];this.data.length=write;this.stride*=2;}
   }previous=point;
  }this.xyz=end;
 }
 arc(start,end,fields,clockwise){
  let center;
  if(fields.I!==undefined||fields.J!==undefined)center=[start[0]+(fields.I||0)*this.units,start[1]+(fields.J||0)*this.units];
  else if(fields.R!==undefined){
   const dx=end[0]-start[0],dy=end[1]-start[1],chord=Math.hypot(dx,dy),radius=Math.abs(fields.R*this.units);
   if(!chord||chord>2*radius+1e-5)throw Error('Arc circulaire invalide.');
   const h=Math.sqrt(Math.max(0,radius*radius-chord*chord/4)),side=(clockwise?-1:1)*(fields.R<0?-1:1);
   center=[(start[0]+end[0])/2-side*dy/chord*h,(start[1]+end[1])/2+side*dx/chord*h];
  }else throw Error('Centre d’arc absent.');
  const radius=Math.hypot(start[0]-center[0],start[1]-center[1]),endRadius=Math.hypot(end[0]-center[0],end[1]-center[1]);
  if(radius<1e-8||Math.abs(radius-endRadius)>Math.max(.05,radius*.005))throw Error('Rayon d’arc incohérent.');
  const from=Math.atan2(start[1]-center[1],start[0]-center[0]);let delta=Math.atan2(end[1]-center[1],end[0]-center[0])-from;
  if(clockwise){if(delta>=-1e-8)delta-=2*Math.PI;}else if(delta<=1e-8)delta+=2*Math.PI;
  const steps=Math.ceil(Math.max(Math.abs(delta)/.08,Math.abs(delta)*radius/1.5));if(steps>4096)throw Error('Arc trop complexe.');
  return Array.from({length:steps},(_,i)=>i===steps-1?end:[center[0]+radius*Math.cos(from+delta*(i+1)/steps),center[1]+radius*Math.sin(from+delta*(i+1)/steps),start[2]+(end[2]-start[2])*(i+1)/steps]);
 }
 finish(){if(!this.count)throw Error('Aucun trajet de dépôt trouvé dans ce fichier.');
  if(this.waits)this.warn('Les attentes de chauffe, calibrages et changements d’outil ne sont pas chronométrés.');
  if(this.stride>1)this.warn('Aperçu simplifié pour limiter la mémoire du navigateur.');
  this.warn('Durées calculées à vitesse constante ; accélérations et mouvements réels non mesurés.');
  return {schema:1,segments:new Float32Array(this.data),stride:STRIDE,totalSeconds:this.at,layers:this.layerRows,bounds:this.bounds,
   depositionSegments:this.count,preparationSegments:this.preparationSegments,displayedSegments:this.data.length/STRIDE,simplified:this.stride>1,warnings:[...this.warnings],timing:'kinematic_estimate',partTemperatureMeasured:false};
 }
}
export function parseGCode(text,limit){if(new TextEncoder().encode(text).length>MAX_BYTES)throw Error('Fichier trop volumineux.');const parser=new ToolpathParser(limit);for(const line of text.split(/\r?\n/))parser.line(line);return parser.finish();}
export function nearest(rows,at){if(!rows.length)return null;let low=0,high=rows.length;while(low<high){const middle=(low+high)>>1;if(rows[middle].at<at)low=middle+1;else high=middle;}const a=rows[Math.max(0,low-1)],b=rows[Math.min(rows.length-1,low)];return Math.abs(a.at-at)<=Math.abs(b.at-at)?a:b;}
export function alignLayer(model,samples,at){
 const sample=nearest(samples,at);if(!sample||!sample.connected||Math.abs(sample.at-at)>30)return null;
 const total=model.layers.length?model.layers.at(-1).end:0,sameCount=sample.layers==null||Math.round(sample.layers)===model.layers.length;
 const row=sample.layer!=null&&sameCount?model.layers.find(layer=>layer.number===Math.round(sample.layer)):null;
 // Layer numbers that do not match the sliced file: fall back to the reported progress.
 if(!row)return Number.isFinite(sample.progress)&&total>0?{time:total*Math.max(0,Math.min(1,sample.progress)),layer:null,approximate:true,source:'progress'}:null;
 const same=samples.filter(s=>s.connected&&s.layer===sample.layer),next=samples.find(s=>s.connected&&s.at>sample.at&&s.layer>sample.layer);
 const first=same[0]?.at;const fraction=next&&first!=null&&next.at>first?Math.max(0,Math.min(1,(at-first)/(next.at-first))):.5;
 return {time:row.start+(row.end-row.start)*fraction,layer:row.number,approximate:true};
}
export function temperaturePaths(samples,key,target,width=780,height=210,zoom=false){
 if(!samples.length)return {actual:'',target:'',start:0,end:1,max:100};
 const start=samples[0].at,end=Math.max(start+1,samples.at(-1).at);let low=Infinity,high=-Infinity;
 for(const row of samples)for(const field of [key,target])if(Number.isFinite(row[field])){low=Math.min(low,row[field]);high=Math.max(high,row[field]);}
 if(low===Infinity){low=0;high=50;}const maximum=Math.max(50,high),padding=Math.max(1,(high-low)*.1);
 const bottom=zoom?Math.floor((low-padding)*2)/2:0,top=zoom?Math.ceil((high+padding)*2)/2:Math.ceil(maximum/25)*25,pad=35,w=width-pad-10,h=height-35;
 const path=field=>{let text='',previous=null;for(const row of samples){const value=row[field];if(!row.connected||!Number.isFinite(value)){previous=null;continue;}const x=pad+(row.at-start)/(end-start)*w,y=10+(1-(value-bottom)/(top-bottom))*(h-10);text+=(previous!==null&&!row.gap_before&&(row.compacted||row.at-previous<=30)?'L':'M')+x.toFixed(2)+','+y.toFixed(2);previous=row.at;}return text;};
 return {actual:path(key),target:path(target),start,end,min:bottom,max:top,width,height};
}
