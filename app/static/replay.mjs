import {nearest,alignLayer,temperaturePaths} from './replay-core.mjs';
import {ReplayViewer} from './replay-viewer.mjs';
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clock=seconds=>{const n=Math.max(0,Math.round(Number(seconds)||0));return (n>=3600?Math.floor(n/3600)+':':'')+String(Math.floor(n/60)%60).padStart(2,'0')+':'+String(n%60).padStart(2,'0');};
const SERIES={t1:['Tête 1','target1'],t2:['Tête 2','target2'],t3:['Tête 3','target3'],t4:['Tête 4','target4'],bed:['Plateau','bed_target'],chamber:['Chambre','chamber_target']};
export class ReplayPage{
 constructor(root,api){this.root=root;this.api=api;this.generation=0;this.model=null;this.viewer=null;this.worker=null;this.timer=null;this.playTimer=null;this.visible=false;this.follow=true;this.imageVisible=false;
  document.addEventListener('visibilitychange',()=>{if(document.hidden){this.pause();clearTimeout(this.timer);}else if(this.visible)this.schedule();});
  this.resize=new ResizeObserver(()=>{const width=Math.floor(this.root.clientWidth);if(this.visible&&this.data&&this.$('#replay-series')&&width!==this.layoutWidth){this.layoutWidth=width;this.chart();this.seek(this.cursor||0);}});
 }
 $(selector){return this.root.querySelector(selector);}
 async open(preferred){
  this.hide();this.visible=true;this.data=null;this.imageVisible=false;this.imageFailed=null;this.root.classList.remove('replay-show-photo');const generation=++this.generation;
  this.root.innerHTML='<div class="empty-state"><h2>Ouverture du carnet de relecture…</h2><p>Lecture des impressions conservées sur le serveur.</p></div>';
  const [history,status]=await Promise.all([this.api('/api/history'),this.api('/api/replay/status')]);if(generation!==this.generation)return;
  if(!status.enabled){this.root.innerHTML='<div class="empty-state"><h2>Mesures indisponibles</h2><p>L’enregistreur ne répond pas. Les commandes de l’imprimante restent dans la vue d’ensemble.</p></div>';return;}
  this.jobs=history.jobs.filter(job=>/^[a-f0-9]{32}$/.test(job.id));this.status=status;this.offline=status.mode==='offline_read_only';
  this.root.innerHTML=`<div class="replay-toolbar"><label>Impression<select id="replay-job" aria-label="Impression à relire">${this.jobs.map(job=>`<option value="${job.id}">${esc(job.file)}${job.state==='printing'&&!this.offline?' · en cours':''}</option>`).join('')}</select></label><button class="button" id="replay-show-image">Image enregistrée</button><button class="button" id="replay-refresh">Actualiser</button></div><p class="field-help" id="replay-coverage"></p><div id="replay-body" hidden>
   <div class="replay-grid"><article class="card"><div class="card-heading"><h2>Trajet prévu</h2><span class="badge" id="replay-path-state">Chargement</span></div><div class="replay-stage"><canvas id="replay-canvas" aria-label="Trajet prévu, rotation par glissement et zoom à la molette" tabindex="0"></canvas><p id="replay-path-message" class="replay-stage-message"></p></div><div class="replay-legend"><span class="replay-age-bar"></span><span>Récent</span><span id="replay-age-label">120 s ou plus</span></div><p class="replay-caption">Couleur : âge estimé du dépôt ; la température de la pièce n’est pas mesurée.</p><p id="replay-selection" class="replay-caption">Cliquer sur un segment : sélection. Flèches : rotation ; +/− : zoom.</p></article>
   <article class="card replay-photo-card"><div class="card-heading"><h2>Image enregistrée</h2></div><div class="replay-image-stage"><img id="replay-image" alt="Image conservée sur le serveur pour cet instant" hidden><p id="replay-image-note">Les images sont chargées lorsque tu les affiches.</p></div><p class="replay-caption">Rapprochement par heure d’enregistrement sur le serveur. L’instant exact d’exposition de la caméra n’est pas connu.</p></article></div>
   <article class="card replay-timeline"><div class="replay-timeline-controls"><button class="button" id="replay-play">Lire</button><label>Vitesse<select id="replay-speed"><option value="1">×1</option><option value="10" selected>×10</option><option value="60">×60</option></select></label><label>Chronologie<select id="replay-mode"><option value="recorded">Enregistrée</option><option value="planned">Trajet estimé</option></select></label><label>Aller couche<input id="replay-layer" type="number" min="1" max="1" step="1" value="1" disabled></label><button class="text-button" id="replay-follow">Dernier relevé</button><strong id="replay-time">00:00</strong></div><input id="replay-seek" type="range" min="0" max="1" step="0.1" value="0" aria-label="Instant de la relecture"><div class="replay-timeline-labels"><span id="replay-start-label">Début de l’impression observée</span><span id="replay-end"></span></div><p id="replay-sync-note" class="field-help"></p><details class="replay-method"><summary>Méthode et limites</summary><p>Le trajet vient du fichier tranché. Ses durées sont estimées à vitesse constante, sans reproduire les accélérations ni les attentes de chauffe. Le rapprochement avec le réel utilise les couches rapportées par la machine ; la position instantanée de la buse n’est pas mesurée. Les courbes en degrés Celsius sont les lectures des sondes de la machine. Aucun modèle thermique de la pièce n’est appliqué.</p><p id="replay-model-notes"></p></details></article>
   <article class="card replay-chart-card"><div class="card-heading"><h2>Sondes machine</h2><select id="replay-series" aria-label="Sonde affichée">${Object.entries(SERIES).map(([key,[name]])=>`<option value="${key}">${name}</option>`).join('')}</select></div><div id="replay-chart"></div><div class="replay-chart-key"><span>━━ <span>Mesure</span> · °C</span><span>┄┄ <span>Consigne</span> · °C</span><strong id="replay-reading"></strong></div><p class="replay-caption">Les interruptions de mesure restent visibles. L’export conserve tous les échantillons ; le graphique peut en sélectionner une partie en gardant les extrêmes thermiques.</p><div class="replay-chart-options"><label class="check-label"><input id="replay-zoom" type="checkbox">Zoom sur les variations</label><button class="text-button" id="replay-svg">Télécharger la figure SVG</button></div></article>
   <article class="card replay-events-card"><div class="card-heading"><h2>Événements / exports</h2><div class="inline-actions"><a id="replay-csv" class="button small">CSV des mesures</a><a id="replay-json" class="button small">Dossier JSON</a></div></div><div id="replay-events" class="compact-list"></div><p class="replay-caption">Les exports peuvent contenir le nom de ta pièce. Choisis les données à partager avant une publication.</p></article></div>`;
  if(!this.jobs.length){this.$('#replay-coverage').textContent='Les prochaines impressions observées apparaîtront ici.';return;}
  const jid=this.jobs.some(job=>job.id===preferred)?preferred:this.jobs[0].id;
  this.$('#replay-job').value=jid;this.$('#replay-job').onchange=()=>{this.follow=true;this.load(this.$('#replay-job').value).catch(error=>this.message(error.message));};
  this.$('#replay-refresh').onclick=()=>this.load(this.$('#replay-job').value).catch(error=>this.message(error.message));
  this.$('#replay-seek').oninput=()=>{this.follow=false;this.seek(Number(this.$('#replay-seek').value));};
  this.$('#replay-mode').onchange=()=>{this.pause();this.range();this.seek(this.$('#replay-mode').value==='planned'?0:this.data.recording.first_at-this.origin);};
  this.$('#replay-series').onchange=()=>{this.chart();this.seek(this.cursor||0);};
  this.$('#replay-svg').onclick=()=>this.exportSVG();
  this.$('#replay-zoom').onchange=()=>{this.chart();this.seek(this.cursor||0);};
  this.$('#replay-chart').onclick=event=>{const svg=this.$('#replay-chart svg');if(!svg||!this.paths)return;const rect=svg.getBoundingClientRect(),x=(event.clientX-rect.left)/rect.width*this.paths.width,fraction=Math.max(0,Math.min(1,(x-35)/(this.paths.width-45)));this.pause();this.follow=false;this.$('#replay-mode').value='recorded';this.range();this.seek(this.paths.start-this.origin+fraction*(this.paths.end-this.paths.start));};
  this.prepareSensorTable();
  this.$('#replay-layer').onchange=()=>{const layer=this.model?.layers.find(layer=>layer.number===Number(this.$('#replay-layer').value));if(layer){this.pause();this.follow=false;this.$('#replay-mode').value='planned';this.range();this.seek(layer.end);}};
  this.$('#replay-play').onclick=()=>this.playTimer?this.pause():this.play();
  this.$('#replay-follow').onclick=()=>{this.follow=true;this.$('#replay-mode').value='recorded';this.range();this.seek(Math.max(0,(this.data.recording.last_at||this.origin)-this.origin));};
  this.$('#replay-show-image').onclick=()=>{this.imageVisible=!this.imageVisible;this.root.classList.toggle('replay-show-photo',this.imageVisible);this.$('#replay-show-image').textContent=this.imageVisible?'Trajet 3D':'Image enregistrée';if(!this.imageVisible){this.$('#replay-image').removeAttribute('src');this.$('#replay-image').hidden=true;}this.seek(this.cursor||0);};
  this.$('#replay-image').onerror=()=>{this.imageFailed=this.$('#replay-image').getAttribute('src');this.$('#replay-image').hidden=true;this.$('#replay-image-note').textContent='Cette image est indisponible. Les mesures et le trajet restent consultables.';};
  this.$('#replay-zoom').checked=true;this.resize.observe(this.root);await this.load(jid);
 }
 message(value){const node=this.$('#replay-coverage');if(node)node.textContent=value;}
 async load(jid,background=false){
  if(!/^[a-f0-9]{32}$/.test(jid))return;
  const generation=this.generation;if(!background){this.imageVisible=false;this.root.classList.remove('replay-show-photo');this.$('#replay-show-image').textContent='Image enregistrée';this.$('#replay-image').removeAttribute('src');this.pause();this.worker?.terminate();this.worker=null;this.viewer?.dispose();this.viewer=null;this.model=null;this.jid=jid;this.$('#replay-path-message').textContent='Lecture du fichier tranché…';this.$('#replay-path-state').textContent='Chargement';history.replaceState(null,'','#replay/'+jid);this.follow=!this.offline&&['printing','paused','heating','calibrating','busy','preparing'].includes(this.jobs.find(job=>job.id===jid)?.state);}
  const data=await this.api('/api/replay/job/'+jid);if(generation!==this.generation||jid!==this.jid||!this.visible)return;
  this.data=data;this.origin=data.job.started;this.$('#replay-body').hidden=false;
  const first=data.recording.first_at;
  this.message((data.synthetic?'Démonstration · données fictives. ':'')+(data.recording.samples?`${data.recording.samples.toLocaleString((globalThis.VITROUS_LOCALE||'fr-FR'))} relevés · toutes les ${data.interval_seconds} s environ${data.recording.partial?' · enregistrement commencé après le début de l’impression':''}.`:'Aucune courbe conservée pour cette impression. Les anciennes températures ne sont pas reconstituées.'));
  if(data.recording.last_at)this.message(this.$('#replay-coverage').textContent+' Dernier relevé : '+new Date(data.recording.last_at*1000).toLocaleString((globalThis.VITROUS_LOCALE||'fr-FR'))+'.');
  if(data.recorder_error)this.message(this.$('#replay-coverage').textContent+' '+data.recorder_error);
  this.$('#replay-csv').href='/api/replay/job/'+jid+'/export.csv';this.$('#replay-json').href='/api/replay/job/'+jid+'/export.json';
  this.$('#replay-events').innerHTML=data.events.length?data.events.map(event=>`<div class="compact-item"><div><strong>${esc(event.title)}</strong><p>${new Date(event.created*1000).toLocaleString((globalThis.VITROUS_LOCALE||'fr-FR'))}</p></div></div>`).join(''):'<p class="replay-caption">Aucun événement associé à cette impression.</p>';
  this.$('#replay-show-image').disabled=!data.frames.length;
  if(!background){
   this.$('#replay-mode').value=data.recording.samples?'recorded':'planned';
   const latest=data.samples.at(-1),hottest=latest?[1,2,3,4].sort((a,b)=>(latest['target'+b]||0)-(latest['target'+a]||0))[0]:1;this.$('#replay-series').value='t'+hottest;
   if(data.file?.info?.sliced){
    try{this.worker=new Worker(new URL('./replay-worker.mjs',import.meta.url),{type:'module'});}catch{this.pathError('Ce navigateur ne permet pas l’aperçu du trajet. Les mesures restent consultables.');}
    if(this.worker){
    const worker=this.worker;worker.onmessage=event=>{if(generation!==this.generation||this.worker!==worker||jid!==this.jid)return;
     if(event.data.model){this.model=event.data.model;worker.terminate();this.worker=null;this.$('#replay-path-state').textContent=this.model.simplified?'Aperçu simplifié':'Trajet estimé';this.$('#replay-path-message').textContent='';this.$('#replay-model-notes').textContent=this.model.warnings.join(' ');
      try{this.viewer=new ReplayViewer(this.$('#replay-canvas'),this.model,selection=>this.selected(selection));}catch(error){this.$('#replay-path-message').textContent=error.message;}
      this.$('#replay-layer').disabled=false;this.$('#replay-layer').max=this.model.layers.at(-1).number;this.range();this.seek(this.cursor||0);
     }else if(event.data.error){worker.terminate();this.worker=null;this.pathError(event.data.error);}};
    worker.onerror=()=>{worker.terminate();this.worker=null;this.pathError('L’aperçu du trajet est indisponible. Les mesures restent consultables.');};
    worker.postMessage({url:'/api/replay/file/'+data.file.id+'/gcode'});
    }
   }else this.pathError('Le fichier tranché associé n’est pas disponible. Les mesures et les images restent consultables.');
  }
  this.range();this.chart();
  const latest=(data.recording.last_at||first||this.origin)-this.origin;
  this.seek(this.follow&&this.$('#replay-mode').value==='recorded'?latest:background?this.cursor||0:this.$('#replay-mode').value==='recorded'?(first||this.origin)-this.origin:0);
  this.schedule();
 }
 prepareSensorTable(){
  const panel=document.createElement('div');panel.className='replay-sensor-table';
  panel.innerHTML='<table><caption>Sondes à l’instant choisi</caption><thead><tr><th>Sonde</th><th>Mesure</th><th>Consigne</th></tr></thead><tbody>'+Object.entries(SERIES).map(([key,[name]])=>`<tr><td><button class="text-button" data-replay-sensor="${key}">${name}</button></td><td data-replay-value="${key}">—</td><td data-replay-target="${key}">—</td></tr>`).join('')+'</tbody></table>';
  this.$('.replay-chart-card').append(panel);
  panel.querySelectorAll('[data-replay-sensor]').forEach(button=>button.onclick=()=>{this.$('#replay-series').value=button.dataset.replaySensor;this.chart();this.seek(this.cursor||0);});
 }
 renderSensors(sample){
  for(const [key,[,target]] of Object.entries(SERIES)){
   const value=this.$('[data-replay-value="'+key+'"]'),setpoint=this.$('[data-replay-target="'+key+'"]');if(!value||!setpoint)continue;
   value.textContent=sample&&sample[key]!=null?sample[key].toFixed(1)+' °C':'—';setpoint.textContent=sample&&sample[target]!=null?sample[target].toFixed(0)+' °C':'—';
  }
 }
 pathError(message){this.$('#replay-path-message').textContent=message;this.$('#replay-path-state').textContent='Sans trajet';}
 range(){if(!this.data)return;const planned=this.$('#replay-mode').value==='planned';this.$('#replay-start-label').textContent=planned?'Début du trajet estimé':'Début de l’impression observée';this.$('#replay-seek').max=Math.max(1,planned?this.model?.totalSeconds||1:(Math.max(this.data.recording.last_at||0,this.data.job.last_seen||0,...this.data.frames.map(frame=>frame.at))-this.origin));this.$('#replay-end').textContent=clock(this.$('#replay-seek').max);this.$('#replay-follow').disabled=!this.data.recording.samples;}
 chart(){
  const [name,target]=SERIES[this.$('#replay-series').value],key=this.$('#replay-series').value,samples=this.data.samples;
  if(!samples.length){this.$('#replay-chart').innerHTML='<p class="replay-caption">Aucun relevé thermique disponible pour cette impression.</p>';return;}
  const width=Math.max(270,Math.round(this.$('#replay-chart').clientWidth-36)),height=width<500?220:240;
  const paths=temperaturePaths(samples,key,target,width,height,this.$('#replay-zoom').checked);this.paths=paths;
  this.$('#replay-chart').innerHTML=`<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${name} : température mesurée et consigne en degrés Celsius"><g class="replay-chart-grid">${[0,.25,.5,.75,1].map(f=>`<path d="M35,${10+(1-f)*(height-45)}H${width-10}"/><text x="29" y="${14+(1-f)*(height-45)}" text-anchor="end">${(paths.min+(paths.max-paths.min)*f).toFixed(paths.max-paths.min<10?1:0)}</text>`).join('')}</g><path class="replay-target" d="${paths.target}"/><path class="replay-actual" d="${paths.actual}"/><path id="replay-chart-cursor" class="replay-cursor" d="M35,10V${height-35}"/><text x="35" y="${height-9}">${clock(paths.start-this.origin)}</text><text x="${width-10}" y="${height-9}" text-anchor="end">${clock(paths.end-this.origin)}</text></svg>`;
 }
 exportSVG(){
  if(!this.data.samples.length)return;const key=this.$('#replay-series').value,[name,target]=SERIES[key],width=1000,height=340,p=temperaturePaths(this.data.samples,key,target,width,height-50,this.$('#replay-zoom').checked),synthetic=this.data.synthetic?' — données fictives':'';
  const content=`<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><title>${name} : mesures de la sonde et consigne${synthetic}</title><desc>Température de sonde machine en degrés Celsius ; aucune température de pièce mesurée. Données temporelles relatives au début observé.${synthetic}</desc><rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" font-size="14" fill="#263344"><text x="35" y="22">${name} — température de sonde (°C)${synthetic}</text><g transform="translate(0,25)">${[0,.25,.5,.75,1].map(f=>`<path d="M35,${10+(1-f)*245}H990" stroke="#dfe5ec"/><text x="29" y="${14+(1-f)*245}" text-anchor="end">${(p.min+(p.max-p.min)*f).toFixed(p.max-p.min<10?1:0)}</text>`).join('')}<path d="${p.target}" fill="none" stroke="#c96a30" stroke-width="2" stroke-dasharray="7 4"/><path d="${p.actual}" fill="none" stroke="#258bb8" stroke-width="2"/><text x="35" y="281">${clock(p.start-this.origin)}</text><text x="990" y="281" text-anchor="end">${clock(p.end-this.origin)}</text></g><text x="35" y="333">Temps écoulé depuis le début observé · trait bleu : mesure · tirets orange : consigne</text></g></svg>`;
  this.exportUrl&&URL.revokeObjectURL(this.exportUrl);this.exportUrl=URL.createObjectURL(new Blob([content],{type:'image/svg+xml'}));const link=document.createElement('a');link.href=this.exportUrl;link.download='temperature-'+key+'.svg';link.click();
 }
 seek(value){
  if(!this.data)return;const maximum=Number(this.$('#replay-seek').max);this.cursor=Math.max(0,Math.min(maximum,Number(value)||0));this.$('#replay-seek').value=this.cursor;this.$('#replay-time').textContent=clock(this.cursor);
  const planned=this.$('#replay-mode').value==='planned',at=this.origin+this.cursor,sample=planned?null:nearest(this.data.samples,at),valid=sample&&sample.connected&&Math.abs(sample.at-at)<=30;
  const aligned=this.model&&!planned?alignLayer(this.model,this.data.samples,at):null,modelTime=planned?this.cursor:aligned?.time||0;
  if(this.model){this.viewer?.seek(modelTime);if(this.viewer?.selection){if(modelTime<this.viewer.selection.deposited)this.$('#replay-selection').textContent='Ce segment n’est pas encore déposé à cet instant du trajet estimé.';else this.selected({...this.viewer.selection,age:modelTime-this.viewer.selection.deposited});}}
  this.$('#replay-sync-note').textContent=planned?'Temps de parcours estimé. Les courbes et les images ne sont pas synchronisées dans ce mode.':aligned?(aligned.layer==null?`Avancement ${Math.round(this.data.samples.length?nearest(this.data.samples,at).progress*100:0)} % rapporté par la machine · couches du fichier différentes, position estimée.`:`Couche ${aligned.layer} rapportée par la machine · position dans la couche estimée.`):'Aucune couche exploitable à cet instant. Le mode Trajet estimé permet d’explorer la pièce.';
  const key=this.$('#replay-series').value;this.$('#replay-reading').textContent=valid&&sample[key]!=null?sample[key].toFixed(1)+' °C':'Mesure indisponible à cet instant';
  const marker=this.$('#replay-chart-cursor');if(marker){marker.hidden=planned;const x=35+Math.max(0,Math.min(1,(at-this.paths.start)/(this.paths.end-this.paths.start)))*(this.paths.width-45);marker.setAttribute('d',`M${x},10V${this.paths.height-35}`);}
  this.renderSensors(valid?sample:null);
  const image=this.$('#replay-image'),note=this.$('#replay-image-note');
  if(!this.imageVisible||planned){image.hidden=true;if(!this.imageVisible)note.textContent='Les images sont chargées lorsque tu les affiches.';else note.textContent='Choisis la chronologie enregistrée pour rapprocher les images.';return;}
  const frame=nearest(this.data.frames,at);if(frame){const source='/api/timelapse/'+this.jid+'/frame/'+frame.index;if(image.getAttribute('src')!==source)image.src=source;image.hidden=this.imageFailed===source;note.textContent='Image la plus proche · écart '+Math.round(Math.abs(frame.at-at))+' s';}else{image.hidden=true;note.textContent='Aucune image conservée pour cette impression.';}
 }
 selected(selection){this.$('#replay-selection').textContent=selection?`Couche ${Math.round(selection.layer)} · outil du fichier ${Math.round(selection.tool)} · dépôt à ${clock(selection.deposited)} du trajet estimé · âge estimé ${Math.round(selection.age)} s · X ${selection.position[0].toFixed(1)}, Y ${selection.position[1].toFixed(1)}, Z ${selection.position[2].toFixed(2)} mm`:'Cliquer sur un segment : sélection. Flèches : rotation ; +/− : zoom.';}
 play(){if(document.hidden)return;if(this.cursor>=Number(this.$('#replay-seek').max)-.1)this.seek(0);this.follow=false;this.$('#replay-play').textContent='Pause';let previous=performance.now();this.playTimer=setInterval(()=>{const now=performance.now(),delta=(now-previous)/1000;previous=now;this.seek(this.cursor+delta*Number(this.$('#replay-speed').value));if(this.cursor>=Number(this.$('#replay-seek').max))this.pause();},150);}
 pause(){clearInterval(this.playTimer);this.playTimer=null;const button=this.$('#replay-play');if(button)button.textContent='Lire';}
 schedule(){clearTimeout(this.timer);if(!this.offline&&this.visible&&!document.hidden&&this.data&&['printing','paused','pausing','heating','calibrating','busy','preparing','resuming','error'].includes(this.data.job.state))this.timer=setTimeout(()=>this.load(this.jid,true).catch(()=>{this.message('Actualisation interrompue. Les dernières mesures conservées restent affichées.');this.schedule();}),10000);}
 hide(){this.visible=false;this.generation++;this.pause();clearTimeout(this.timer);this.worker?.terminate();this.worker=null;this.viewer?.dispose();this.viewer=null;this.resize.disconnect();if(this.exportUrl){URL.revokeObjectURL(this.exportUrl);this.exportUrl=null;}this.$('#replay-image')?.removeAttribute('src');}
}
