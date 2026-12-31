import {esc} from './view-model.mjs';

const OUTCOMES={done:'Fait',refused:'Refusé',expired:'Expiré',cancelled:'Non envoyé',uncertain:'À vérifier',error:'Échec'};
// Model text is escaped first; only bold and code marks are then rendered.
export const markup=text=>esc(text).replace(/\*\*([^*\n]+)\*\*/g,'<strong>$1</strong>').replace(/`([^`\n]+)`/g,'<code>$1</code>');

export function itemMarkup(item){
 if(item.role==='action')return `<div class="chat-action ${OUTCOMES[item.outcome]?item.outcome:''}"><strong>${esc(item.title)}</strong> · <span>${esc(OUTCOMES[item.outcome]||'À vérifier')}</span>${item.queue?'<button class="text-button" data-page="queue">Voir la file</button>':''}${item.detail?`<div>${esc(item.detail)}</div>`:''}</div>`;
 return `<div class="chat-bubble ${item.role==='user'?'user':''}" translate="no">${markup(item.text)}</div>`;
}
export function proposalMarkup(card){
 return `<section class="chat-proposal ${card.danger?'danger':''}" aria-label="Action à confirmer"><h3>${esc(card.title)}</h3>${card.details.length?`<dl>${card.details.map(([label,value])=>`<dt>${esc(label)}</dt><dd${['Qualité','Supports'].includes(label)?'':' translate="no"'}>${esc(value)}</dd>`).join('')}</dl>`:''}<div class="chat-proposal-actions"><button class="button ${card.danger?'danger':'primary'}" data-chat-answer="yes">${esc(card.button)}</button><button class="button" data-chat-answer="no">Refuser</button></div></section>`;
}

const SERVERS={here:['Ollama · 127.0.0.1','11434','127.0.0.1'],lmstudio:['LM Studio','1234'],ollama:['Ollama','11434'],magnitude:['Magnitude','10100/inference']};
export function assistantCard(server){
 return `<article class="card settings-card"><h2>Assistant</h2><p>Le modèle qui répond à côté de la caméra. Il tourne sur cet ordinateur ou sur un autre de ton réseau privé ; rien ne part vers un service en ligne.</p><form id="assistant-settings"><label>Logiciel<select name="kind"><option value="">Choisir pour remplir l’adresse</option>${Object.entries(SERVERS).map(([key,[name]])=>`<option value="${key}" translate="no">${name}</option>`).join('')}</select></label><label>Adresse du serveur de modèle<input name="url" type="text" inputmode="url" autocomplete="off" spellcheck="false" maxlength="300" value="${esc(server.url)}" placeholder="Vide : assistant désactivé"></label><label>Jeton, si le serveur en demande un<input name="key" type="password" autocomplete="new-password" maxlength="512" placeholder="${server.key_set?'Déjà enregistré · laisser vide pour conserver':'Saisie masquée · conservée sur le serveur'}"></label><p class="field-help">127.0.0.1 désigne la machine où tourne Vitrous, par exemple le NAS. Pour un autre ordinateur, mets son adresse à la place.</p><p class="field-help">${server.slicing?'Tranchage disponible dans la discussion.':'Aucun trancheur relié à ce serveur : l’assistant ne peut pas trancher.'}</p><button class="button small" type="submit">Enregistrer et tester</button></form><p class="form-result" id="assistant-result" role="status"></p></article>`;
}
export function bindAssistant({api,toast,changed}){
 const form=document.getElementById('assistant-settings'),result=document.getElementById('assistant-result');
 form.elements.kind.onchange=()=>{
  const kind=SERVERS[form.elements.kind.value];if(!kind)return;
  let host='127.0.0.1';try{host=new URL(form.elements.url.value).hostname||host;}catch{/* no usable address yet */}
  form.elements.url.value=`http://${kind[2]||host}:${kind[1]}`;
 };
 form.onsubmit=async event=>{
  event.preventDefault();const button=form.querySelector('[type=submit]');button.disabled=true;result.textContent='';
  try{
   const saved=await api('/api/chat/server',{url:form.elements.url.value,key:form.elements.key.value});
   form.elements.url.value=saved.url;form.elements.key.value='';
   result.textContent=!saved.url?'Assistant désactivé.':saved.models?'Le serveur répond. Choisis le modèle dans la discussion.':'Adresse enregistrée, mais le serveur ne répond pas ou refuse le jeton.';
   toast('Les réglages sont enregistrés.',true);changed();
  }catch(error){result.textContent=error.message;}finally{button.disabled=false;}
 };
}

export class ChatPanel{
 constructor({api,visible,acted}){
  Object.assign(this,{api,visible,acted,timer:null,shown:'',card:'',catalog:null,catalogAt:0,busy:false});
  this.el=Object.fromEntries(['card','log','pending','status','form','text','send','stop','clear','model'].map(id=>[id,document.getElementById('chat-'+id)]));
  const {form,text,stop,clear,model,pending}=this.el;
  form.onsubmit=event=>{event.preventDefault();this.submit();};
  text.onkeydown=event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();this.submit();}};
  // The page translator leaves text areas alone.
  for(const name of ['placeholder','aria-label'])text.setAttribute(name,globalThis.vitrousT?.(text.getAttribute(name))??text.getAttribute(name));
  text.oninput=()=>this.grow();
  stop.onclick=()=>this.call('/api/chat/stop',{});
  clear.onclick=()=>this.call('/api/chat/clear',{});
  model.onchange=()=>{try{localStorage.setItem('vitrous-chat-model',model.value);}catch{/* storage disabled */}};
  pending.onclick=event=>{const button=event.target.closest('[data-chat-answer]');if(button&&this.state?.pending)this.answer(button.dataset.chatAnswer==='yes');};
 }
 restart(){this.state=null;this.catalog=null;this.catalogAt=0;this.shown='';this.card='';this.el.model.replaceChildren();}
 grow(){const {text}=this.el;text.style.height='auto';text.style.height=Math.min(text.scrollHeight+2,130)+'px';}
 message(text,warning=false){const {status}=this.el;status.textContent=text||'';status.hidden=!text;status.classList.toggle('warning',warning);}
 async call(path,body){
  if(this.busy)return false;this.busy=true;
  try{this.render(await this.api(path,body));return true;}
  catch(error){this.message(error.message,true);return false;}
  finally{this.busy=false;this.schedule();}
 }
 async submit(){
  const {text,model}=this.el,value=text.value.trim();if(!value||this.state?.running)return;
  if(await this.call('/api/chat/send',{text:value,...(model.value?{model:model.value}:{})})){text.value='';this.grow();}
 }
 async answer(accept){
  const id=this.state.pending.id;this.el.pending.querySelectorAll('button').forEach(button=>button.disabled=true);
  if(!await this.call('/api/chat/decide',{id,accept}))this.card='';
  if(accept)this.acted();
 }
 async sync(){
  clearTimeout(this.timer);
  if(!this.visible()||this.state?.configured===false)return;
  if(!this.busy)try{const before=this.state?.running;this.render(await this.api('/api/chat'));if(before&&!this.state.running)this.acted();}catch{/* the page already reports a lost server */}
  if(this.state?.configured&&Date.now()-this.catalogAt>30000)await this.models();
  this.schedule();
 }
 schedule(){clearTimeout(this.timer);if(this.state?.configured!==false&&this.visible())this.timer=setTimeout(()=>this.sync(),this.state?.running?1000:5000);}
 async models(){
  this.catalogAt=Date.now();
  try{this.catalog=await this.api('/api/chat/models');}catch{return;}
  const {model}=this.el,{models,available}=this.catalog;let saved='';try{saved=localStorage.getItem('vitrous-chat-model')||'';}catch{/* storage disabled */}
  const wanted=[model.value,saved,this.catalog.default].find(name=>name&&models.some(row=>row.name===name));
  // A loaded model is marked: picking another makes the PC load it first.
  model.replaceChildren(...(wanted?[]:[new Option('—','')]),...models.map(row=>new Option((row.loaded?'● ':'')+(row.label||row.name),row.name)));
  model.value=wanted||'';model.hidden=!available;
  if(this.state)this.render(this.state);
 }
 render(state){
  this.state=state;const {card,log,pending,send,stop,clear,text}=this.el;
  card.hidden=!state.configured;card.parentElement.classList.toggle('with-chat',state.configured);if(!state.configured)return;
  const items=JSON.stringify(state.items);
  if(items!==this.shown){
   this.shown=items;
   log.innerHTML=state.items.length?state.items.map(itemMarkup).join(''):'<p class="chat-empty">Pose une question sur l’imprimante ou demande une action. Rien ne part sans ta confirmation.</p>';
   log.scrollTop=log.scrollHeight;
  }
  const id=state.pending?.id||'';
  if(id!==this.card){this.card=id;pending.innerHTML=state.pending?proposalMarkup(state.pending):'';if(id)log.scrollTop=log.scrollHeight;}
  send.hidden=state.running;stop.hidden=!state.running;clear.hidden=!state.items.length||state.running;
  text.disabled=false;
  // A model without a graphics card can take minutes: the count shows it is still working.
  if(!state.running)this.since=0;else this.since||=Date.now();
  const waited=state.running?Math.floor((Date.now()-this.since)/1000):0;
  if(state.running)this.message(state.activity+(waited<15?'':` ${Math.floor(waited/60)}:${String(waited%60).padStart(2,'0')}`));
  else if(state.error)this.message(state.error,true);
  else if(this.catalog&&!this.catalog.available)this.message('Modèle indisponible : son serveur est arrêté ou l’adresse a changé.',true);
  else this.message('');
 }
}
