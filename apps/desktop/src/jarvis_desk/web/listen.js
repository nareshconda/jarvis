(function(){if(window.__jdWait)return;window.__jdWait=1;var n=0;(function go(){
var b=document.getElementById('btnMic'),s=document.getElementById('stateBadge'),w=document.getElementById('wsSummary');
if(!b||!s||b.classList.contains('on')||n++>240){window.__jdWait=0;return}
if((s.dataset.state&&s.dataset.state!=='disconnected')||(n>20&&w&&w.textContent==='Connected')){b.click();setTimeout(function(){window.__jdWait=0},1500);return}
setTimeout(go,250)})()})()
