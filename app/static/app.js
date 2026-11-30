// Private camera transport shared by the app and Homepage widget. No printer commands.
(function(root){
 'use strict';
 class AtelierCamera{
  constructor(image,options={}){
   this.image=image;this.options=options;this.active=false;this.generation=0;this.request=0;this.failures=0;
   this.timer=null;this.watchdog=null;this.cycle=null;this.controller=null;this.urls=new Set();this.currentUrl=null;this.busy=false;
   const connection=root.navigator?.connection;
   this.mobile=options.mobile??(!!root.matchMedia?.('(pointer: coarse)').matches||connection?.saveData===true||/^(slow-2g|2g|3g)$/.test(connection?.effectiveType||''));
   image.addEventListener('load',()=>this.loaded());image.addEventListener('error',()=>this.failed());
  }
  notify(phase,extra={}){this.options.onState?.({phase,transport:this.mode,...extra});}
  clearTimers(){for(const key of ['timer','watchdog','cycle']){root.clearTimeout(this[key]);this[key]=null;}}
  releaseUrls(keep=null){for(const url of this.urls)if(url!==keep){root.URL.revokeObjectURL(url);this.urls.delete(url);}}
  start(){if(this.active)return;this.active=true;this.failures=0;this.generation++;this.mode=this.mobile?'snapshot':'mjpeg';this.connect();}
  stop(){this.active=false;this.generation++;this.request++;this.clearTimers();this.controller?.abort();this.controller=null;this.busy=false;this.image.removeAttribute('src');this.releaseUrls();this.currentUrl=null;}
  connect(){if(!this.active)return;if(this.mode==='snapshot')this.snapshot();else this.stream();}
  stream(){
   this.clearTimers();const generation=this.generation;this.notify('connecting');
   this.image.src='/camera/stream?t='+Date.now();
   this.watchdog=root.setTimeout(()=>{if(!this.active||this.generation!==generation)return;if(this.image.naturalWidth>0)this.notify('live');else this.fallback();},8000);
   this.cycle=root.setTimeout(()=>{if(this.active&&this.generation===generation)this.stream();},170000);
  }
  fallback(){if(!this.active)return;this.clearTimers();this.mode='snapshot';this.image.removeAttribute('src');this.notify('connecting');this.snapshot();}
  async snapshot(){
   if(!this.active||this.busy)return;this.busy=true;
   const generation=this.generation,request=++this.request;this.controller=new root.AbortController();const controller=this.controller;
   const current=()=>this.active&&this.generation===generation&&this.request===request;
   this.watchdog=root.setTimeout(()=>{if(current())this.failed();},8000);
   try{
    const response=await root.fetch('/camera/snapshot?t='+Date.now(),{cache:'no-store',signal:controller.signal});
    if(!response.ok||!/^image\/jpeg(?:;|$)/i.test(response.headers.get('Content-Type')||''))throw Error('Camera response unavailable');
    const blob=await response.blob();if(!blob.size||blob.size>2*1024*1024)throw Error('Camera frame too large');
    if(!current())return;
    const url=root.URL.createObjectURL(blob);this.urls.add(url);this.currentUrl=url;this.image.src=url;
   }catch{if(current())this.failed();}
   finally{if(current())this.busy=false;}
  }
  loaded(){
   if(!this.active)return;
   root.clearTimeout(this.watchdog);this.watchdog=null;
   if(this.mode==='mjpeg'){this.notify('live',{at:Date.now()});return;}
   if(!this.currentUrl||this.image.src!==this.currentUrl)return;
   this.failures=0;this.releaseUrls(this.currentUrl);this.notify('live',{at:Date.now()});
   root.clearTimeout(this.timer);this.timer=root.setTimeout(()=>this.snapshot(),1000);
  }
  failed(){
   if(!this.active)return;
   if(this.mode==='mjpeg'){this.fallback();return;}
   this.request++;this.busy=false;this.clearTimers();this.controller?.abort();this.controller=null;
   this.image.removeAttribute('src');this.releaseUrls();this.currentUrl=null;
   const delay=Math.min(15000,1000*2**Math.min(this.failures++,4));
   this.notify('retrying',{retry_ms:delay});const generation=this.generation;
   this.timer=root.setTimeout(()=>{if(this.active&&this.generation===generation){this.notify('connecting');this.snapshot();}},delay);
  }
 }
 root.AtelierCamera=AtelierCamera;
 if(typeof module!=='undefined'&&module.exports)module.exports={AtelierCamera};
})(typeof window!=='undefined'?window:globalThis);
