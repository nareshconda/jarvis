(function(){
  var ha=document.querySelector('home-assistant'), h=ha&&ha.hass;
  if(!h||!h.states||!Object.keys(h.states).length) return '';
  var ok={'switch':1,light:1,media_player:1,remote:1,binary_sensor:1,device_tracker:1,person:1,climate:1,fan:1,vacuum:1,input_boolean:1,cover:1,lock:1,humidifier:1};
  return JSON.stringify(Object.keys(h.states).filter(function(k){return ok[k.split('.')[0]]}).map(function(k){var s=h.states[k];return {id:k,name:String(s.attributes&&s.attributes.friendly_name||k),state:String(s.state)}}).sort(function(a,b){return a.name.localeCompare(b.name)}));
})()
