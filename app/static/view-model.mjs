export const ACTIVE=new Set(['printing','paused','pausing','heating','resuming','calibrating','busy','preparing','error']);
export const LABELS={ready:'Prête',idle:'Prête',printing:'En impression',paused:'En pause',pausing:'Mise en pause',heating:'Chauffage',resuming:'Reprise',calibrating:'Calibration',busy:'Préparation',preparing:'Préparation',completed:'Terminée',cancelled:'Annulée',canceled:'Arrêtée',error:'Erreur',interrupted:'Fin non observée'};
export const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
export const num=(v,min=0,max=Infinity)=>typeof v==='number'&&Number.isFinite(v)&&v>=min&&v<=max?v:null;
export const duration=value=>num(value)===null?'—':value>=3600?`${Math.floor(value/3600)} h ${String(Math.floor(value%3600/60)).padStart(2,'0')}`:`${Math.floor(value/60)} min`;
export const bytes=value=>value>=1073741824?`${(value/1073741824).toFixed(1)} Go`:value>=1048576?`${(value/1048576).toFixed(1)} Mo`:`${Math.ceil(value/1024)} Ko`;
export const grams=value=>num(value)===null?'—':`${value<100?value.toFixed(1):Math.round(value)} g`;
export const money=value=>num(value)===null?'—':new Intl.NumberFormat((globalThis.VITROUS_LOCALE||'fr-FR'),{style:'currency',currency:'EUR'}).format(value);
export const date=value=>num(value)===null?'—':new Date(value*1000).toLocaleString((globalThis.VITROUS_LOCALE||'fr-FR'),{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'});
export function statusView(data){
 const state=data?.state||null,age=num(data?.age_seconds),online=!!data?.configured&&!!data?.connected&&age!==null&&age<=35&&!!state;
 const cameraOnly=!data?.configured&&data?.camera_configured===true;
 const active=online&&ACTIVE.has(state.state)&&typeof state.file==='string'&&!!state.file.trim();
 return {state,online,active,cameraOnly,cameraReady:data?.camera_configured===true,progress:num(state?.progress,0,1),
  label:cameraOnly?'Caméra seule':!data?.configured?'À connecter':!online?'Hors ligne':data?.pending_launch&&!active?'Lancement à vérifier':LABELS[state.state]||'État inconnu',
  stale:!!state&&!online,ready:online&&!data?.pending_launch&&['ready','idle'].includes(state.state)};
}
export function filterFiles(files,query='',filter='all',part=null){
 const q=query.trim().toLocaleLowerCase('fr');
 return files.filter(file=>(!q||[file.name,file.title,file.tags,file.part_name,file.profile_name,...(file.info?.tools||[]).map(t=>t.material)].filter(Boolean).join(' ').toLocaleLowerCase('fr').includes(q))&&
  (filter!=='sliced'||file.info?.sliced)&&(filter!=='models'||!file.info?.sliced)&&(filter!=='favorite'||file.favorite)&&(filter!=='verified'||file.verified)&&(!part||file.part_id===part));
}
export function suggestedSlot(tool,slots){
 const eligible=slots.filter(slot=>slot.loaded&&(!tool.material||slot.material?.toLowerCase()===tool.material.toLowerCase()));
 const exact=eligible.filter(slot=>tool.color&&slot.color?.toUpperCase()===tool.color.toUpperCase());
 return exact.length===1?exact[0].slot:eligible.length===1?eligible[0].slot:'';
}
export function eta(state){
 if(!state||!['printing','heating','resuming','preparing'].includes(state.state)||num(state.remaining)===null||num(state.observed_at)===null)return null;
 return state.observed_at+state.remaining;
}
