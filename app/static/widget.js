(function(){
 'use strict';
 const ACTIVE=new Set(['printing','paused','pausing','heating','resuming','calibrating','busy','preparing','error']);
 const LABELS={printing:'IMPRESSION EN COURS',paused:'EN PAUSE',pausing:'MISE EN PAUSE',heating:'CHAUFFAGE',resuming:'REPRISE',calibrating:'CALIBRATION',busy:'PRÉPARATION',preparing:'PRÉPARATION',error:'ERREUR IMPRIMANTE'};
 let PARENT=window.location.origin;
 const numeric=(v,min=0,max=Infinity)=>typeof v==='number'&&Number.isFinite(v)&&v>=min&&v<=max?v:null;
 function viewFor(data){
   if(!data)return{phase:'unreachable',active:false,label:'SERVEUR INJOIGNABLE',state:null,progress:null};
   const state=data.state||null,age=numeric(data.age_seconds),progress=numeric(state?.progress,0,1);
   if(!data.configured)return{phase:'waiting',active:false,camera_only:data.connection_mode==='camera'&&data.camera_configured===true,label:data.connection_mode==='camera'?'CAMÉRA SEULE':'À CONNECTER',state:null,progress:null};
   if(!data.connected||age===null||age>35||!state)return{phase:'offline',active:false,label:'HORS LIGNE',state,progress};
   if(ACTIVE.has(state.state)&&typeof state.file==='string'&&state.file.trim())return{phase:'active',active:true,label:LABELS[state.state],state,progress};
   return{phase:state.state==='completed'?'completed':'ready',active:false,label:state.state==='completed'?'IMPRESSION TERMINÉE':'PRÊTE À IMPRIMER',state,progress};
 }
 function cameraWanted(view,visibility,hidden,paused){return view.active&&visibility&&!hidden&&!paused;}
 if(typeof module!=='undefined'&&module.exports)module.exports={viewFor,cameraWanted};
 if(typeof document==='undefined')return;
 const $=selector=>document.querySelector(selector),embedded=window.parent!==window;
 let view=viewFor(null),parentVisible=!embedded,paused=false,cameraOpen=false,cameraFailed=false,cycle=null,pollTimer=null,polling=false,heightFrame=0,cameraOpenedAt=0;
 const cameraClient=typeof window.AtelierCamera==='function'?new window.AtelierCamera($('#feed'),{onState:event=>{
   const live=event.phase==='live';$('#feed').hidden=!live;$('#camera-placeholder').hidden=live;$('#retry').hidden=true;
   if(live){$('#camera-transport').textContent=(event.transport==='snapshot'?'Direct mobile · ':'Direct · ')+new Date(event.at||Date.now()).toLocaleTimeString((globalThis.VITROUS_LOCALE||'fr-FR'));}
   else{$('#camera-transport').textContent=event.phase==='retrying'?'Reconnexion automatique…':'Connexion privée…';$('#camera-message').textContent=event.phase==='retrying'?'La caméra se reconnecte.':'Connexion à la caméra…';$('#camera-detail').textContent='Les images passent par le serveur. Le suivi et les commandes restent indépendants.';}
 }}):null;
 const duration=n=>numeric(n)===null?'—':n>=3600?`${Math.floor(n/3600)} h ${String(Math.floor(n%3600/60)).padStart(2,'0')}`:`${Math.floor(n/60)} min`;
 const degrees=n=>numeric(n,0,400)===null?'—':Math.round(n)+' °C';
 function report(){if(!embedded)return;cancelAnimationFrame(heightFrame);heightFrame=requestAnimationFrame(()=>{window.parent.postMessage({type:'print-overview',phase:view.phase,active:view.active,progress:view.progress,height:Math.ceil($('#overview').getBoundingClientRect().height)},PARENT);});}
 function cameraStop(){cameraClient?.stop();cameraOpen=false;$('#feed').hidden=true;$('#camera-placeholder').hidden=false;$('#camera-transport').textContent='Caméra en veille';}
 function cameraSync(){
   if(!cameraClient){$('#camera-message').textContent='Recharge la page pour reconnecter la caméra.';return;}
   const wanted=cameraWanted(view,parentVisible,document.hidden,paused);
   $('#camera-toggle').textContent=paused?'Afficher la vidéo':'Masquer la vidéo';
   if(!wanted){cameraStop();$('#retry').hidden=true;$('#camera-message').textContent=paused?'Vidéo masquée.':'Caméra en veille.';$('#camera-detail').textContent=paused?'Clique sur « Afficher la vidéo » pour reprendre.':'Le direct reprend quand cette fenêtre est visible.';return;}
   if(cameraOpen)return;
   cameraOpen=true;cameraOpenedAt=Date.now();cameraClient.start();
 }
 function render(data){
   if(cameraOpen&&cameraClient?.mode==='mjpeg'&&Date.now()-cameraOpenedAt>15000&&data?.camera_health?.error&&numeric(data.camera_health.frame_age)!==null&&data.camera_health.frame_age>8)cameraClient.fallback();
   if(data?.machine)$('#printer-name').textContent=data.machine.name;$('#chamber').parentElement.hidden=data?.machine?.chamber===false;
   $('#recording-note').textContent=data?.timelapse_enabled?'Timelapse activé dans Vitrous':'Direct privé';
   if(['light','dark'].includes(data?.theme))document.documentElement.dataset.theme=data.theme;else delete document.documentElement.dataset.theme;
   const previous=view;view=viewFor(data);if(previous.active!==view.active||previous.phase!==view.phase)cameraFailed=false;
   const state=view.state;$('#overview').dataset.phase=view.phase;$('#badge').textContent=view.label;$('#live').hidden=!view.active;$('#idle').hidden=view.active;
   const titles={waiting:'Imprimante à connecter.',ready:'Imprimante au repos.',completed:'Impression terminée.',offline:'L’imprimante ne répond plus.',unreachable:'La liaison avec l’atelier est interrompue.'};
   $('#idle-title').textContent=view.camera_only?'La caméra est accessible depuis le serveur.':titles[view.phase]||'';
   $('#idle-copy').textContent=view.camera_only?'Accès Flashforge conservé. Le suivi automatique et les commandes nécessitent un accès LAN compatible.':view.phase==='waiting'?'Connecte l’imprimante à son arrivée. Cette vue s’agrandira automatiquement pendant une impression.':view.phase==='completed'?(state?.file||'La fin de l’impression a été observée.') :view.phase==='ready'?'La caméra et le suivi apparaîtront ici dès qu’une impression sera détectée.':state?.file?'Dernier travail observé : '+state.file:'Les mesures ne sont plus présentées comme actuelles.';
   $('#idle-link').textContent=view.camera_only?'Regarder la caméra':view.phase==='waiting'?'Connecter la machine':'Ouvrir Vitrous';$('#idle-link').href=view.camera_only?'/#camera':view.phase==='waiting'?'/#connection':'/';
   $('#filename').textContent=state?.file||'—';$('#percent').textContent=view.progress===null?'—':Math.round(view.progress*100)+' %';$('#progress').style.width=(view.progress===null?0:view.progress*100)+'%';
   const bar=$('.track');if(view.progress===null)bar.removeAttribute('aria-valuenow');else bar.setAttribute('aria-valuenow',String(Math.round(view.progress*100)));
   $('#layers').textContent=numeric(state?.layer)===null?'—':`${state.layer} / ${numeric(state.layers)===null?'—':state.layers}`;$('#elapsed').textContent=duration(state?.elapsed);$('#remaining').textContent=duration(state?.remaining);$('#bed').textContent=degrees(state?.bed);$('#chamber').textContent=degrees(state?.chamber);
   $('#job-note').textContent=state?.error?'Code imprimante : '+String(state.error).slice(0,50):state?.state==='paused'?'Estimation du temps restant suspendue pendant la pause.':'';
   $('#job').textContent=view.active?'EN DIRECT · '+(view.label||''):view.phase==='offline'?'Dernières mesures conservées · commandes dans Vitrous':'Caméra · progression · suivi d’impression';
   $('#age').textContent=state&&numeric(state.observed_at)!==null?'Relevé '+new Date(state.observed_at*1000).toLocaleTimeString((globalThis.VITROUS_LOCALE||'fr-FR'),{hour:'2-digit',minute:'2-digit',second:'2-digit'})+(numeric(data?.age_seconds)===null?'':' · '+Math.floor(data.age_seconds)+' s'):'Aucun relevé';
   cameraSync();report();
 }
 async function update(){
   if(polling)return;polling=true;clearTimeout(pollTimer);const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),6000);
   try{const response=await fetch('/api/status',{cache:'no-store',signal:controller.signal});if(!response.ok)throw Error();render(await response.json());}catch{render(null);}finally{clearTimeout(timeout);polling=false;pollTimer=setTimeout(update,document.hidden?30000:5000);}
 }
 window.addEventListener('message',event=>{if(event.origin!==PARENT||event.source!==window.parent||event.data?.type!=='print-visibility'||typeof event.data.visible!=='boolean')return;parentVisible=event.data.visible;cameraSync();});
 document.addEventListener('visibilitychange',()=>{cameraSync();if(!document.hidden)update();});
 $('#camera-toggle').onclick=()=>{paused=!paused;if(!paused)cameraFailed=false;cameraSync();};$('#retry').onclick=()=>{cameraFailed=false;cameraSync();};
 new ResizeObserver(report).observe($('#overview'));window.addEventListener('pagehide',cameraStop);fetch('/api/ui-config').then(r=>r.ok?r.json():{}).then(c=>{if(c.embed_origin)PARENT=c.embed_origin;}).catch(()=>{}).finally(update);
})();
