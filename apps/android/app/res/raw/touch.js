(function(){
  if(window.__jdTouch) return; window.__jdTouch=1;
  var WANT=/slider|range|swiper|splide|carousel|leaflet|maplibre|ha-map|control-circular|color-(wheel|temp)|joystick|xterm/i;
  addEventListener('touchstart',function(e){
    var busy=e.touches.length>1, path=e.composedPath();
    for(var i=0;i<path.length&&!busy;i++){ var k=path[i]; if(!k||k.nodeType!==1||k===document.body||k===document.documentElement) continue;
      var c=typeof k.className==='string'?k.className:'';
      if((k.localName==='input'&&/^(range|text|search)$/.test(k.type))||k.localName==='canvas'||k.localName==='textarea'||WANT.test(k.localName)||WANT.test(c)||k.getAttribute('role')==='slider') busy=true;
      else if(k.scrollWidth>k.clientWidth+4){ var o=getComputedStyle(k).overflowX; if(o==='auto'||o==='scroll') busy=true; }
    }
    console.debug(busy?'jd:hold':'jd:free');
  },{capture:true,passive:true});
})()
