'use strict';
// Parent pages share a cookie, so discard the old page in every open tab
// when the browser signs out, switches accounts or pairs as a child.
const parentSession = (() => {
  const channel = typeof BroadcastChannel === 'function' ?
    new BroadcastChannel('together-parent-session') : null;
  function leave(){
    document.body.hidden=true;
    for(const form of document.forms)form.reset();
    const search=document.getElementById('calendarSearch');
    if(search)search.value='';
    window.location.replace(window.location.pathname);
  }
  function watch(isSignedIn){
    if(channel)channel.onmessage=()=>{if(isSignedIn())leave()};
    window.addEventListener('pageshow',event=>{if(event.persisted)leave()});
  }
  function changed(){channel?.postMessage('changed')}
  return {leave,watch,changed};
})();
