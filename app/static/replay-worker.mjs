import {ToolpathParser,MAX_BYTES} from './replay-core.mjs';
self.onmessage=async event=>{
 const {url}=event.data||{};
 try{
  const parsed=new URL(url,self.location.href);
  if(parsed.origin!==self.location.origin||!/^\/api\/replay\/file\/[a-f0-9]{32}\/gcode$/.test(parsed.pathname)||parsed.search)throw Error('Trajet demandé hors de la bibliothèque.');
  const response=await fetch(parsed.href,{cache:'no-store'});if(!response.ok)throw Error('Ce fichier ne fournit pas de trajet compatible.');
  const reader=response.body.getReader(),decoder=new TextDecoder(),parser=new ToolpathParser();let pending='',bytes=0,last=0;
  while(true){const {value,done}=await reader.read();if(done)break;bytes+=value.length;if(bytes>MAX_BYTES){await reader.cancel();throw Error('Trajet trop volumineux.');}
   pending+=decoder.decode(value,{stream:true});const lines=pending.split('\n');pending=lines.pop();for(const line of lines)parser.line(line);
   if(pending.length>65536){await reader.cancel();throw Error('Ligne de trajet trop volumineuse.');}
   if(bytes-last>1024*1024){last=bytes;self.postMessage({progress:bytes});}
  }
  pending+=decoder.decode();if(pending)parser.line(pending);
  const model=parser.finish();self.postMessage({model},[model.segments.buffer]);
 }catch{self.postMessage({error:'Trajet non pris en charge ou transfert interrompu. La relecture des mesures reste disponible.'});}
};
