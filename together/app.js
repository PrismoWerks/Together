/* Together's browser code keeps all user text in textContent. */
const $ = selector => document.querySelector(selector);
const state = {user:null, users:[], items:[], csrf:'', page:'today', pending:null};
const descriptions = {
  today:['Today','Agreed plans, open proposals, and recent updates.'],
  kids:['Kids','Schedules, activities, handoffs, and what the children need.'],
  home:['Home','Shared tasks, spending decisions, and household logistics.'],
  us:['Us','A place for voluntary check-ins and conversations.'],
  decisions:['Decisions','What has been suggested, changed, and agreed.'],
  mine:['My Home','Notes and plans only you can see.']
};

function notice(message){$('#notice').textContent=message; if(message)setTimeout(()=>{if($('#notice').textContent===message)$('#notice').textContent=''},6500)}
async function request(path,method='GET',payload=null){
  const options={method,credentials:'same-origin',headers:{}};
  if(payload!==null){options.headers['Content-Type']='application/json';options.body=JSON.stringify(payload)}
  if(method!=='GET'&&path!=='/api/login')options.headers['X-Together-CSRF']=state.csrf;
  const response=await fetch(path,options);
  const data=await response.json();
  if(response.status===401&&state.user)parentSession.leave();
  if(!response.ok)throw new Error(data.error||'Request failed.');
  if(['/api/login','/api/logout'].includes(path))
    parentSession.changed();
  return data;
}
function element(tag,className='',text=''){
  const node=document.createElement(tag);
  if(className)node.className=className;
  node.textContent=text;
  return node;
}
function humanDate(value){
  if(!value)return '';
  const date=new Date(value+'T12:00:00');
  return Number.isNaN(date.getTime())?value:new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',year:'numeric'}).format(date);
}
function humanTime(seconds){return new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'}).format(new Date(seconds*1000))}
function statusText(item){
  return {suggested:'Suggested · awaiting response',change_suggested:'Change suggested',agreed:'Agreed',declined:'Declined',canceled:'Canceled',posted:item.kind==='question'?'Question':item.kind==='checkin'?'Check-in':item.kind==='task'?'Task':item.kind==='event'?'Calendar item':'Update',done:'Done'}[item.status]||item.status;
}
function otherPerson(){return state.users.find(user=>user.id!==state.user.id)}
function visibleItems(){
  const items=state.items;
  if(state.page==='mine')return items.filter(item=>item.scope==='private');
  const shared=items.filter(item=>item.scope==='shared');
  if(['kids','home','us'].includes(state.page))return shared.filter(item=>item.section===state.page);
  if(state.page==='decisions')return shared.filter(item=>item.kind==='proposal');
  const now=new Date();const week=new Date(now);week.setDate(now.getDate()+7);
  const localDay=date=>[date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
  const day=localDay(now),end=localDay(week);
  return shared.filter(item=>
    (item.kind==='proposal'&&['suggested','change_suggested','agreed'].includes(item.status))||
    (item.due_date&&item.due_date>=day&&item.due_date<=end)||
    item.updated_at>=Date.now()/1000-7*86400
  );
}
function actionButton(label,handler){const button=element('button','',label);button.type='button';button.addEventListener('click',handler);return button}
function openResponse(item,action){
  state.pending={item,action};
  $('#replyTitle').textContent=action==='reply'?'Reply':action==='suggest_change'?'Suggest a change':action==='agree'?'Agree to this plan':action==='decline'?'Decline this proposal':'Cancel this proposal';
  $('#replyHint').textContent=action==='suggest_change'?'Describe the change you suggest. The original proposer can then agree or decline.':action==='reply'?'Your reply will be visible to both people.':'Your response and its time will appear in the shared history.';
  $('#replyNote').value='';
  $('#replyNote').required=action==='reply'||action==='suggest_change';
  $('#replyDialog').showModal();
}
function renderItem(item){
  const card=element('article','card');
  card.append(element('span','badge '+(item.scope==='private'?'private':item.status),item.scope==='private'?'Private':statusText(item)));
  card.append(element('h2','',item.title));
  const meta=[item.scope==='shared'?'Together':'My Home',item.section==='us'?'Us':item.section==='kids'?'Kids':'Home',item.author_name];
  if(item.due_date)meta.push(humanDate(item.due_date));
  card.append(element('div','meta',meta.join(' · ')));
  if(item.body)card.append(element('p','body',item.body));
  const actions=element('div','actions');
  if(item.scope==='shared'&&item.kind==='proposal'){
    const author=item.author_id===state.user.id;
    if(item.status==='suggested'&&!author){
      actions.append(actionButton('Agree',()=>openResponse(item,'agree')),
        actionButton('Suggest a change',()=>openResponse(item,'suggest_change')),
        actionButton('Decline',()=>openResponse(item,'decline')));
    }else if(item.status==='change_suggested'&&author){
      actions.append(actionButton('Agree to change',()=>openResponse(item,'agree')),
        actionButton('Decline',()=>openResponse(item,'decline')));
    }else if(['suggested','change_suggested'].includes(item.status)&&author){
      actions.append(actionButton('Cancel proposal',()=>openResponse(item,'cancel')));
    }
  }
  if(item.scope==='shared')actions.append(actionButton('Reply',()=>openResponse(item,'reply')));
  if(item.kind==='task'&&item.status==='posted')actions.append(actionButton('Mark done',async()=>{
    try{await request(`/api/items/${item.id}/complete`,'POST',{});await refresh()}catch(error){notice(error.message)}
  }));
  if(actions.childElementCount)card.append(actions);
  const meaningful=item.events.filter(event=>event.note||event.action!=='created');
  if(meaningful.length){
    const history=element('div','history'),details=element('details'),summary=element('summary','',`History · ${meaningful.length}`),list=element('ol');
    for(const event of meaningful){
      const label={suggest_change:'suggested a change',agree:'agreed',decline:'declined',cancel:'canceled',reply:'replied',completed:'completed the task'}[event.action]||event.action;
      const row=element('li','',`${event.actor_name} ${label} · ${humanTime(event.created_at)}`);
      if(event.note)row.append(element('div','',event.note));
      list.append(row);
    }
    details.append(summary,list);history.append(details);card.append(history);
  }
  return card;
}
function renderGuide(){
  const guide=$('#sectionGuide');guide.replaceChildren();
  if(state.page==='kids'){
    guide.hidden=false;
    guide.append(element('h2','','Dates you both agree on'));
    guide.append(element('p','','Use Google Calendar for the shared schedule you both choose. Together keeps suggestions separate until they are agreed. Calendar access and event sync are not connected yet.'));
    const link=element('a','google-link','Open Google Calendar ↗');
    link.href='https://calendar.google.com/calendar/u/0/r';
    link.target='_blank';link.rel='noopener noreferrer';
    guide.append(link);
    return;
  }
  if(state.page!=='us'){guide.hidden=true;return}
  guide.hidden=false;
  guide.append(element('h2','','A check-in can start privately'));
  guide.append(element('p','','Choose a prompt, write what matters, and decide whether it belongs in My Home or Together. A shared check-in does not require an immediate reply.'));
  const prompts=element('div','prompts');
  for(const title of ['What went well?','What would help?','What should we discuss?'])
    prompts.append(actionButton(title,()=>openComposer({title,kind:'checkin',scope:'private',section:'us'})));
  guide.append(prompts);
}
function render(){
  $('#signIn').hidden=!!state.user;$('#workspace').hidden=!state.user;
  if(!state.user)return;
  const [title,description]=descriptions[state.page];
  $('#pageTitle').textContent=title;$('#pageDescription').textContent=description;
  $('#area').textContent=state.page==='mine'?'Private space':'Shared space';
  $('#userName').textContent=state.user.display_name;
  const other=otherPerson();
  $('#pilotBanner').textContent=other
    ?`Local pilot · Signed in as ${state.user.display_name}. Shared items are visible to ${other.display_name} on this computer. No messages or invitations are sent.`
    :'Local pilot · Only your account exists. Shared items stay on this computer until a second account is deliberately created. No invitation has been sent.';
  $('#newItem').textContent=state.page==='mine'?'Add a private item':'Add to Together';
  renderGuide();
  document.querySelectorAll('#navigation button').forEach(button=>button.classList.toggle('active',button.dataset.page===state.page));
  const items=visibleItems(),list=$('#items');list.replaceChildren();
  $('#itemCount').textContent=`${items.length} ${items.length===1?'item':'items'}`;
  if(!items.length)list.append(element('p','empty',state.page==='mine'?'Your private Home is empty. Add a note, task, or plan when you want to.':'Nothing here yet. Add a plan, question, update, or check-in when it would help.'));
  else items.forEach(item=>list.append(renderItem(item)));
}
parentSession.watch(()=>!!state.user);
async function refresh(){
  try{const data=await request('/api/state');
    if(state.csrf&&data.csrf!==state.csrf){parentSession.leave();return}
    Object.assign(state,data);render()}
  catch(error){state.user=null;state.items=[];render();if(!error.message.includes('Sign in'))notice(error.message)}
}
$('#loginForm').addEventListener('submit',async event=>{
  event.preventDefault();
  try{await request('/api/login','POST',{username:$('#username').value,password:$('#password').value});$('#password').value='';await refresh()}
  catch(error){notice(error.message)}
});
$('#signOut').addEventListener('click',async()=>{
  try{await request('/api/logout','POST',{});parentSession.leave()}
  catch(error){notice(error.message)}
});
$('#navigation').addEventListener('click',event=>{
  const button=event.target.closest('[data-page]');if(!button)return;
  state.page=button.dataset.page;render();
});
function openComposer(defaults={}){
  $('#itemForm').reset();
  $('#scope').value=defaults.scope||(state.page==='mine'?'private':'shared');
  $('#section').value=defaults.section||(['kids','home','us'].includes(state.page)?state.page:'kids');
  $('#kind').value=defaults.kind||(state.page==='us'?'checkin':'proposal');
  $('#title').value=defaults.title||'';
  $('#sharingHint').textContent=$('#scope').value==='private'?'Only you can see this item.':'A shared item is visible to both accounts. A proposal needs the other person to agree before it becomes a plan.';
  $('#itemDialog').showModal();
}
$('#newItem').addEventListener('click',()=>openComposer());
$('#scope').addEventListener('change',()=>{$('#sharingHint').textContent=$('#scope').value==='private'?'Only you can see this item.':'Both accounts can see this item when a second account exists.'});
$('#itemCancel').addEventListener('click',()=>$('#itemDialog').close());
$('#replyCancel').addEventListener('click',()=>$('#replyDialog').close());
$('#itemForm').addEventListener('submit',async event=>{
  event.preventDefault();
  const payload={scope:$('#scope').value,section:$('#section').value,kind:$('#kind').value,title:$('#title').value,body:$('#body').value,due_date:$('#dueDate').value};
  try{await request('/api/items','POST',payload);$('#itemDialog').close();if(payload.scope==='private')state.page='mine';await refresh();notice('Saved to '+(payload.scope==='private'?'My Home.':'Together.'))}
  catch(error){notice(error.message)}
});
$('#replyForm').addEventListener('submit',async event=>{
  event.preventDefault();
  const {item,action}=state.pending;
  const path=`/api/items/${item.id}/${action==='reply'?'reply':'respond'}`;
  const payload=action==='reply'?{note:$('#replyNote').value}:{action,note:$('#replyNote').value};
  try{await request(path,'POST',payload);$('#replyDialog').close();state.pending=null;await refresh();notice('Response saved.')}
  catch(error){notice(error.message)}
});
refresh();
