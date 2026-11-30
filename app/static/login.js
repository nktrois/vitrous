const form=document.getElementById('login'),result=document.getElementById('result');
form.addEventListener('submit',async event=>{
 event.preventDefault();const button=form.querySelector('button');button.disabled=true;result.textContent='';
 try{
  const response=await fetch('/api/login',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:form.elements.token.value})});
  if(response.ok){location.replace('/');return;}
  const data=await response.json().catch(()=>({}));result.textContent=data.error||'Connexion refusée.';
 }catch{result.textContent='Vitrous ne répond pas.';}
 finally{button.disabled=false;form.elements.token.value='';}
});
