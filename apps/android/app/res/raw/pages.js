(function(){
  if(window.__jdPages) return JSON.stringify(window.__jdPages);
  var ha=document.querySelector('home-assistant'), h=ha&&ha.hass;
  if(!h||!h.panels||!h.callWS) return '';
  if(window.__jdAsk) return ''; window.__jdAsk=1;
  var all=Object.values(h.panels).filter(function(p){return p.component_name==='lovelace'||p.component_name==='home'||p.component_name==='energy'}), title=function(p){var t=p.title?(h.localize('panel.'+p.title)||p.title):p.url_path; return t==='lovelace'?'Overview':t};
  Promise.all(all.map(function(p){
    if(p.component_name!=='lovelace') return [{name:title(p),path:'/'+p.url_path}];
    return h.callWS({type:'lovelace/config',url_path:p.url_path==='lovelace'?null:p.url_path}).catch(function(){return {}}).then(function(c){
      var v=(c&&c.views||[]).filter(function(x){return !x.subview});
      if(v.length<2) return [{name:title(p),path:'/'+p.url_path}];
      return v.map(function(x,i){return {name:title(p)+': '+(x.title||x.path||('page '+(i+1))),path:'/'+p.url_path+'/'+(x.path||i)}});
    });
  })).then(function(r){ window.__jdPages=[].concat.apply([],r); });
  return '';
})()
