(function(){
  if(window.__jdHa) return; window.__jdHa=1;
  var SIDE=":host{--mdc-drawer-width:0px!important;--ha-sidebar-width:0px!important}ha-sidebar{display:none!important}";
  var HEAD=".header{display:none!important}#view,hui-view-container{padding-top:0!important;margin-top:0!important;min-height:100vh!important}:host{--header-height:0px!important}";
  function put(root,id,text){ if(!root.getElementById(id)){ var s=document.createElement('style'); s.id=id; s.textContent=text; root.appendChild(s); } }
  function find(root,depth){
    if(!root||depth>7) return;
    var kids=root.querySelectorAll('*');
    for(var i=0;i<kids.length;i++){ var k=kids[i], s=k.shadowRoot; if(!s) continue;
      if(k.localName==='hui-root'){ put(s,'jd-head',HEAD); return; }
      if(/^(ha-sidebar|hui-view|hui-card)/.test(k.localName)) continue;
      find(s,depth+1); }
  }
  function tidy(){ try{
    var ha=document.querySelector('home-assistant'), m=ha&&ha.shadowRoot&&ha.shadowRoot.querySelector('home-assistant-main');
    if(m&&m.shadowRoot){ put(m.shadowRoot,'jd-side',SIDE); find(m.shadowRoot,0); }
  }catch(e){} }
  tidy(); var n=0,t=setInterval(function(){ tidy(); if(++n>120) clearInterval(t); },250);
  addEventListener('location-changed',function(){ [100,500,1500].forEach(function(d){ setTimeout(tidy,d); }); });
})()
