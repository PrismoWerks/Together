'use strict';

// Together is a view of Home's current sources, not a second data store.
let togetherProfile = 'family';
let togetherMode = 'week';
let togetherSelectedDay = '';
const togetherMailbox = {family:null,child_one:null,child_two:null};
let togetherMailboxLoading = false;
let togetherMailboxStatus = '';
let togetherPlans = null;
let togetherPlanCalendar = null;
let togetherPlansLoading = false;
let togetherPlansStatus = '';

function requestTogetherPlans(force = false) {
  if(togetherPlansLoading || (!force && togetherPlans))return;
  togetherPlansLoading=true;
  send('togetherPlans',{op:'list'});
}
function togetherPlansReady(reply) {
  togetherPlansLoading=false;
  if(reply?.error){togetherPlansStatus=reply.error;togetherPlans=[];togetherPlanCalendar=[];}
  else if(Array.isArray(reply?.plans)&&Array.isArray(reply.calendar)){
    togetherPlans=reply.plans;togetherPlanCalendar=reply.calendar;
    togetherPlansStatus=reply.saved?'Saved in Home.':'';
  }
  if(homeView==='Together')renderTogether();
  else if(model?.context==='Today'&&homeView==='Personal'&&insightsTab==='Me')renderInsights();
}
function togetherMeetLink(value) {
  try{const url=new URL(value);return url.origin==='https://meet.google.com'&&
    /^\/[a-z]{3}-[a-z]{4}-[a-z]{3}\/?$/.test(url.pathname)?url.origin+url.pathname:null}
  catch{return null}
}
function togetherPlanCompose(mode = 'plan') {
  const recap=mode==='recap',meet=mode==='meet';
  const kind=node('select');
  for(const [label,value] of [['Calendar plan','event'],
    ['Shared task','task'],['Note to each other','note']])kind.append(new Option(label,value));
  const title=node('input');title.maxLength=recap?108:meet?102:120;
  title.placeholder=recap?'What was the call about?':meet?'What is the call about?':'What are we planning?';
  const day=node('input');day.type='date';day.value=togetherSelectedDay;
  const start=node('input');start.type='time';start.setAttribute('aria-label','Start time');
  const end=node('input');end.type='time';end.setAttribute('aria-label','End time');
  const location=node('input');location.maxLength=160;
  location.placeholder=meet?'Paste Google Meet link':'Place or Meet link (optional)';
  const detail=node('textarea');detail.maxLength=1200;detail.rows=4;
  detail.placeholder=recap?'What did you hear? What needs correction or follow-up?':'Details for both parents';
  if(recap||meet){kind.value=recap?'note':'event';kind.hidden=true;}
  const validation=node('p');
  popup('Together',recap?'Add a call recap':meet?'Plan a Google Meet call':'Add a shared plan',
    node('p',recap?'One parent’s summary, with room for the other parent to correct it. No call is recorded and this is not an agreement.':
      meet?'Paste a Meet link from an account you choose. The other parent can agree to the proposed time. Together does not send an invitation or record the call.':
      'Calendar plans and tasks wait for the other parent to agree. Use Plan a meal for household meals.'),
    kind,title,day,start,end,location,detail,validation,button('Save in Home',()=>{
      if(!title.value.trim())return;
      if(meet&&!togetherMeetLink(location.value)){
        validation.textContent='Paste a Google Meet link, such as https://meet.google.com/abc-defg-hij.';return;
      }
      send('togetherPlans',{op:'create',kind:kind.value,
        title:recap?'Call recap: '+title.value.trim():meet?'Google Meet call: '+title.value.trim():title.value,
        day:day.value,start_time:start.value,end_time:end.value,
        location:meet?togetherMeetLink(location.value):location.value,detail:detail.value});el('detail').close();
    },'flowAction primary'));
}
function togetherMealCompose() {
  const title=node('input');title.maxLength=120;title.placeholder='What are we having?';
  const day=node('input');day.type='date';day.value=togetherSelectedDay;
  const slot=node('select');for(const [label,value] of [['Breakfast','breakfast'],['Lunch','lunch'],
    ['Dinner','dinner'],['Snack','snack']])slot.append(new Option(label,value));slot.value='dinner';
  const forWho=node('select');for(const [label,value] of [['My household','self'],
    ['Child One and Child Two with me','children'],['Child One with me','child_one'],
    ['Child Two with me','child_two'],['Everyone together','family']])forWho.append(new Option(label,value));
  const sharing=node('select');for(const [label,value] of [['Only me','private'],
    ['Both parents','shared']])sharing.append(new Option(label,value));
  forWho.onchange=()=>{if(forWho.value==='family')sharing.value='shared'};
  const detail=node('textarea');detail.maxLength=1200;detail.rows=2;detail.placeholder='Optional notes';
  const groceries=node('textarea');groceries.maxLength=1200;groceries.rows=2;
  groceries.placeholder='Groceries to remember, one per line';
  const validation=node('p');
  popup('Together','Plan a meal',node('p','“Only me” hides the meal from the other parent’s Together view. This local pilot is still stored on Parent One’s computer.'),
    day,slot,forWho,sharing,title,detail,groceries,validation,
    button('Save meal in Home',()=>{
      if(!day.value||!title.value.trim()){validation.textContent='Add a date and meal.';return}
      if(forWho.value==='family'&&sharing.value!=='shared'){
        validation.textContent='An everyone-together meal must be shared.';return}
      send('togetherPlans',{op:'create',kind:'meal',title:title.value,day:day.value,
        meal_slot:slot.value,meal_for:forWho.value,meal_visibility:sharing.value,
        detail:detail.value,grocery_items:groceries.value});el('detail').close();
    },'flowAction primary'));
}
function togetherPlanReply(row) {
  const input=node('textarea');input.maxLength=600;input.rows=3;
  input.placeholder='Reply for both parents';
  popup('Together','Reply to '+row.title,input,button('Save reply',()=>{
    if(!input.value.trim())return;
    send('togetherPlans',{op:'reply',id:row.id,body:input.value});el('detail').close();
  },'flowAction primary'));
}
function renderTogetherPlans(host) {
  requestTogetherPlans();
  const card=flowCard('SHARED / HOME','Plans and decisions');
  card.append(node('p','Plans saved here are visible to both parents. Proposed dates and meals need the other parent’s answer.'),
    flowAction('Add plan, task, or note',()=>togetherPlanCompose(),true),
    flowAction('Plan Google Meet call',()=>togetherPlanCompose('meet')),
    flowAction('Add call recap',()=>togetherPlanCompose('recap')));
  if(togetherPlansStatus)card.append(node('p',togetherPlansStatus));
  if(!togetherPlans)card.append(note('Loading shared plans…'));
  else if(!togetherPlans.length)card.append(note('No shared plans saved yet.'));
  else for(const row of togetherPlans.filter(row=>row.kind!=='meal').slice(0,20)){
    const item=node('article',null,'togetherPost');
    item.append(node('strong',row.title),node('small',
      [row.day,row.start_time?(row.start_time+(row.end_time?'–'+row.end_time:'')):'',
        row.location,row.kind,row.status,'by '+row.author,
        row.decided_by?'answered by '+row.decided_by:'',
        row.done_by?'finished by '+row.done_by:''].filter(Boolean).join(' · ')));
    if(row.detail)item.append(node('p',row.detail));
    if(row.status==='agreed'&&togetherMeetLink(row.location)){
      const link=node('a','Join Google Meet ↗','flowAction');link.href=togetherMeetLink(row.location);
      link.target='_blank';link.rel='noopener noreferrer';item.append(link);
    }
    for(const reply of row.replies||[])item.append(node('p',`${reply.author}: ${reply.body}`));
    if(row.status==='proposed'&&row.author!=='parent_one'){
      item.append(button('Agree',()=>send('togetherPlans',{op:'decide',id:row.id,agree:true})),
        button('Decline',()=>send('togetherPlans',{op:'decide',id:row.id,agree:false})));
    }
    if(row.kind==='task'&&row.status==='agreed')item.append(button('Mark done',
      ()=>send('togetherPlans',{op:'complete',id:row.id})));
    item.append(button('Reply',()=>togetherPlanReply(row)));
    card.append(item);
  }
  host.append(card);
}

function requestTogetherMailbox(force = false) {
  if(togetherMailboxLoading || (!force && togetherMailbox[togetherProfile]))return;
  togetherMailboxLoading=true;
  send('togetherMailbox',{op:'list',child:togetherProfile});
}
function togetherMailboxReady(reply) {
  togetherMailboxLoading=false;
  if(reply?.error){
    togetherMailboxStatus=reply.error;
    togetherMailbox[togetherProfile]=[];
  }
  else if(reply?.child && Array.isArray(reply.posts)){
    togetherMailbox[reply.child]=reply.posts;
    if(reply.saved)togetherMailbox.family=null;
    togetherMailboxStatus=reply.saved?'Saved in Home.':' ';
  }
  if(homeView==='Together')renderTogether();
}
function togetherPostCard(post) {
  const card=node('article',null,'togetherPost');
  const state=post.state==='pending_parent'?'Waiting for other parent approval':
    post.state==='approved'?'Approved for kids':post.state==='declined'?'Not delivered':'Saved for parents';
  card.append(node('small',`${post.author} · ${state}`));
  if(post.body)card.append(node('p',post.body));
  if(post.image){
    const image=node('img');image.src=post.image;image.alt='Family picture or drawing';
    card.append(image);
  }
  return card;
}
function togetherDraw(child) {
  const board=node('canvas');board.width=480;board.height=300;board.className='togetherCanvas';
  const ctx=board.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,480,300);
  ctx.lineCap='round';ctx.lineJoin='round';ctx.lineWidth=7;ctx.strokeStyle='#2869b7';
  let drawing=false,hasPicture=false;
  const point=event=>{const box=board.getBoundingClientRect();return {
    x:(event.clientX-box.left)*board.width/box.width,
    y:(event.clientY-box.top)*board.height/box.height};};
  board.onpointerdown=event=>{drawing=true;hasPicture=true;board.setPointerCapture(event.pointerId);
    const p=point(event);ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(p.x+.1,p.y+.1);ctx.stroke()};
  board.onpointermove=event=>{if(!drawing)return;const p=point(event);ctx.lineTo(p.x,p.y);ctx.stroke()};
  board.onpointerup=()=>{drawing=false};board.onpointercancel=()=>{drawing=false};
  const colors=node('div',null,'togetherColors');
  for(const [name,color] of [['Blue / azul','#2869b7'],['Red / rojo','#c64949'],
    ['Green / verde','#33875b'],['Black / negro','#222222']]){
    const choice=button(name,()=>{ctx.strokeStyle=color});colors.append(choice);
  }
  const upload=node('input');upload.type='file';upload.accept='image/png,image/jpeg,image/webp';
  upload.setAttribute('aria-label','Choose a photo');
  upload.onchange=()=>{
    const file=upload.files?.[0];if(!file)return;
    if(file.size>12_000_000){togetherMailboxStatus='Choose a photo under 12 MB.';return;}
    const reader=new FileReader();
    reader.onload=()=>{const image=new Image();image.onload=()=>{
      ctx.fillStyle='white';ctx.fillRect(0,0,480,300);
      const scale=Math.min(480/image.width,300/image.height);
      const width=image.width*scale,height=image.height*scale;
      ctx.drawImage(image,(480-width)/2,(300-height)/2,width,height);
      hasPicture=true;
    };image.src=reader.result};reader.readAsDataURL(file);
  };
  const words=node('textarea');words.maxLength=600;words.rows=3;
  words.placeholder='Tell your parents something / Cuéntales algo';
  const save=button('Save for both parents',()=>{
    const kind=hasPicture?(upload.files?.length?'photo':'drawing'):'note';
    const image=hasPicture?board.toDataURL('image/png'):null;
    if(!words.value.trim()&&!image){togetherMailboxStatus='Add a drawing, picture, or words first.';return;}
    send('togetherMailbox',{op:'create_child',child,kind,body:words.value,image});
    el('detail').close();
  },'flowAction primary');
  popup('Together',`${child==='child_one'?'Child One':'Child Two'} · make something`,
    node('p','Both parents can see what you save in Home. / Los dos padres pueden verlo.'),
    board,colors,upload,words,save);
}
function togetherParentDraft() {
  const target=node('select');
  target.append(new Option('Child One','child_one'),new Option('Child Two','child_two'));
  const words=node('textarea');words.rows=4;words.maxLength=600;
  words.placeholder='Write a message for the child';
  popup('Together','Message to a child',
    node('p','This stays pending. The other parent must approve it before it appears in a kid view.'),
    target,words,button('Save pending message',()=>{
      if(!words.value.trim())return;
      send('togetherMailbox',{op:'create_parent',child:target.value,body:words.value});
      el('detail').close();
    },'flowAction primary'));
}
function renderTogetherMailbox(host) {
  requestTogetherMailbox();
  const kid=togetherProfile!=='family';
  const card=flowCard('FAMILY MAILBOX',kid?'Pictures and notes / Dibujos y notas':'Notes, pictures, and approvals');
  card.classList.add('togetherMailbox');
  if(kid){
    card.append(node('p','Make a picture or note for your parents. A parent should stay with you while using this Home view.'),
      flowAction('Draw, add a photo, or write',()=>togetherDraw(togetherProfile),true));
  }else{
    card.append(node('p','Kids’ posts stay in Home for parent review. Messages to kids stay hidden from them until the other parent approves.'),
      flowAction('Write to a child',togetherParentDraft));
  }
  if(togetherMailboxStatus.trim())card.append(node('p',togetherMailboxStatus));
  const posts=togetherMailbox[togetherProfile];
  if(!posts)card.append(note('Loading saved notes…'));
  else if(!posts.length)card.append(note('No saved notes yet.'));
  else for(const post of posts)card.append(togetherPostCard(post));
  host.append(card);
}

function togetherDay(value) {
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  const stamp = Number(value);
  if (!Number.isFinite(stamp) || stamp <= 0) return '';
  const parts = new Intl.DateTimeFormat('en-US', {
    year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(stamp*1000));
  const part = key => parts.find(item => item.type === key)?.value || '';
  return [part('year'),part('month'),part('day')].join('-');
}
function togetherDate(day) { return new Date(day+'T12:00:00Z'); }
function togetherShift(day, count) {
  const date=togetherDate(day);date.setUTCDate(date.getUTCDate()+count);
  return date.toISOString().slice(0,10);
}
function togetherMonday(day) { return togetherShift(day,-((togetherDate(day).getUTCDay()+6)%7)); }
function togetherLabel(day, options) {
  return new Intl.DateTimeFormat('en-US',{timeZone:'UTC',...options}).format(togetherDate(day));
}
function togetherCalendarEvents() {
  const kids=insightsData?.family?.kids || {};
  const rows=[];
  for(const row of [...(kids.calendar||[]),...(kids.school_events||[])]) {
    const date=togetherDay(row.start||row.at||row.start_date||row.date);
    if(date)rows.push({date,title:row.title||row.name||'School event',source:row.source||'Kids calendar',
      child:row.child||'',type:'family',url:row.url||''});
  }
  for(const row of kids.parenting_time||[]) {
    const date=togetherDay(row.start||row.start_date);
    if(date)rows.push({date,title:'Time together',source:'Parenting schedule',child:row.child||'',type:'family'});
  }
  for(const row of kids.meals?.kids_slots||[]) {
    const date=togetherDay(row.date);
    if(date)rows.push({date,title:'Meal plan',source:'Meals & pantry',child:row.child||'',
      type:'meal',details:(row.meals||[]).join(' · ')});
  }
  if(togetherProfile==='family')for(const row of togetherPlanCalendar||[]) {
    rows.push({date:row.date,title:row.title,source:'Together',child:'',
      location:row.location,status:row.status,
      type:'shared',details:[row.start_time?(row.start_time+(row.end_time?'–'+row.end_time:'')):'',
        row.location,row.meal_slot,row.meal_for,row.kind,row.status,row.detail].filter(Boolean).join(' · ')});
  }
  if(togetherProfile==='family')for(const row of home.events||[]) {
    if(row.scope!=='personal')continue;
    const date=togetherDay(row.start);
    if(date)rows.push({date,title:row.title,source:'Your private Home calendar',type:'private',url:row.url||''});
  }
  const seen=new Set();
  return rows.filter(row=>{
    if(togetherProfile!=='family'&&row.child&&row.child.toLowerCase()!==togetherProfile)return false;
    const key=[row.date,row.title,row.type,row.child].join('|');
    if(seen.has(key))return false;
    seen.add(key);return true;
  }).sort((a,b)=>a.date.localeCompare(b.date)||a.title.localeCompare(b.title));
}
function togetherCalendar(host) {
  if(!togetherSelectedDay)togetherSelectedDay=togetherDay(Date.now()/1000);
  const events=togetherCalendarEvents();
  const kid=togetherProfile!=='family';
  const card=flowCard('CALENDAR / HOME',kid?'My week / Mi semana':'Our calendar');
  card.classList.add('togetherCalendar');
  const controls=node('div',null,'togetherControls');
  const shift=togetherMode==='week'?7:28;
  controls.append(button('←',()=>{togetherSelectedDay=togetherShift(togetherSelectedDay,-shift);renderTogether()}),
    node('strong',togetherMode==='week'?
      togetherLabel(togetherMonday(togetherSelectedDay),{month:'short',day:'numeric'})+' – '+
      togetherLabel(togetherShift(togetherMonday(togetherSelectedDay),6),{month:'short',day:'numeric'}):
      togetherLabel(togetherSelectedDay,{month:'long',year:'numeric'})),
    button('→',()=>{togetherSelectedDay=togetherShift(togetherSelectedDay,shift);renderTogether()}),
    button('Today / Hoy',()=>{togetherSelectedDay=togetherDay(Date.now()/1000);renderTogether()}));
  if(!kid)for(const mode of ['week','month']) {
    const choice=button(mode==='week'?'Week':'Month',()=>{togetherMode=mode;renderTogether()});
    choice.setAttribute('aria-pressed',String(togetherMode===mode));controls.append(choice);
  }
  card.append(controls);
  const start=togetherMode==='week'?togetherMonday(togetherSelectedDay):
    togetherMonday(togetherSelectedDay.slice(0,7)+'-01');
  const grid=node('div',null,'togetherDays '+togetherMode);
  const days=togetherMode==='week'?7:42;
  for(let offset=0;offset<days;offset++){
    const date=togetherShift(start,offset);
    const count=events.filter(row=>row.date===date).length;
    const day=button('',()=>{togetherSelectedDay=date;renderTogether()},'togetherDay');
    day.setAttribute('aria-pressed',String(date===togetherSelectedDay));
    day.setAttribute('aria-label',togetherLabel(date,{weekday:'long',month:'long',day:'numeric'})+
      `, ${count} plan${count===1?'':'s'}`);
    day.append(node('span',togetherLabel(date,{weekday:'short'})),
      node('strong',String(togetherDate(date).getUTCDate())));
    if(count)day.append(node('small',kid?'●'.repeat(Math.min(count,3)):`${count} plan${count===1?'':'s'}`));
    grid.append(day);
  }
  card.append(grid);
  const agenda=node('div',null,'togetherAgenda');
  agenda.append(node('h3',togetherLabel(togetherSelectedDay,{weekday:'long',month:'long',day:'numeric'})));
  const selected=events.filter(row=>row.date===togetherSelectedDay);
  if(!selected.length)agenda.append(note('Nothing on this day in the connected sources.'));
  for(const row of selected){
    const item=node('div',null,'togetherEvent');
    item.append(node('strong',row.title),node('small',[row.details,row.child,
      kid?'':row.source].filter(Boolean).join(' · ')));
    if(!kid&&row.status==='agreed'&&togetherMeetLink(row.location)){
      const link=node('a','Join Google Meet ↗','flowAction');link.href=togetherMeetLink(row.location);
      link.target='_blank';link.rel='noopener noreferrer';item.append(link);
    }
    agenda.append(item);
  }
  card.append(agenda);host.append(card);
}
function togetherLearning(host) {
  const name=togetherProfile==='child_one'?'Child One':'Child Two';
  const english=togetherLabel(togetherSelectedDay,{weekday:'long'});
  const spanish={Monday:'lunes',Tuesday:'martes',Wednesday:'miércoles',Thursday:'jueves',
    Friday:'viernes',Saturday:'sábado',Sunday:'domingo'}[english];
  const card=flowCard('LEARNING / APRENDER',name+'’s little mission');
  card.append(node('p',english+' / '+spanish),
    node('p','Count the dots on your day / Cuenta los puntos'),
    node('p','Find something blue / Busca algo azul 🔵'));
  host.append(card);
}
function togetherRows(card, rows, empty, summary) {
  if (!rows.length) return card.append(note(empty));
  for (const row of rows.slice(0, 5)) {
    const title = row.title || row.name || row.label || 'Untitled';
    const detail = summary(row);
    card.append(insightRow(title, detail, row.url));
  }
}

function togetherTime(value) {
  if (!Number.isFinite(Number(value)) || Number(value) <= 0) return '';
  return new Intl.DateTimeFormat('en-US', {
    month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit'
  }).format(new Date(Number(value) * 1000));
}

function renderTogether() {
  const host = el('flowTogether');
  if (!host || !home) return;
  host.replaceChildren();
  const heading = node('div', null, 'togetherHeading');
  heading.append(node('p', 'HOME / TOGETHER', 'flowEyebrow'),
    node('h2', togetherProfile==='family'?'Our days, in one place':
      togetherProfile==='child_one'?'Hi, Child One! / ¡Hola, Child One!':'Hi, Child Two! / ¡Hola, Child Two!'));
  if(togetherProfile==='family')heading.append(node('p',
    'This view reads your Prismo Home sources. Nothing shown here is automatically shared or sent to Parent Two.'));
  else heading.append(node('p', 'Preview on your unlocked Home. A parent should stay with you.'));
  const profiles=node('div',null,'togetherProfiles');
  for(const [key,label] of [['family','Family'],['child_one','Child One'],['child_two','Child Two']]){
    const tab=button(label,()=>{togetherProfile=key;if(key!=='family')togetherMode='week';renderTogether()});
    tab.setAttribute('aria-pressed',String(togetherProfile===key));profiles.append(tab);
  }
  heading.append(profiles);
  const refresh = flowAction('Refresh Home sources', () => {
    send('refresh');
    requestInsightsData(true);
  });
  heading.append(refresh);
  host.append(heading);
  togetherCalendar(host);
  if(togetherProfile!=='family'){
    togetherLearning(host);
    renderTogetherMailbox(host);
    return;
  }
  const purpose=flowCard('FOR BOTH PARENTS','Why Together exists');
  purpose.append(node('p','A shared place to coordinate the children’ days and make decisions together. Joining is voluntary. Plans show who posted and who answered.'),
    node('p','The shared browser view includes selected family dates, meal titles, and content saved in Together. Your personal Home calendar, messages, journals, finances, legal files, location, browsing, and private accounts are not shared there.'),
    node('p','Children see only approved parent notes. Together does not send invitations, write to Google Calendar or Tasks, or record calls. A call recap is one parent’s account and can be corrected; it is not an agreement.'));
  host.append(purpose);
  renderTogetherPlans(host);
  renderTogetherMailbox(host);

  const family = insightsData?.family || {};
  const kids = family.kids || {};
  const parent_two = family.parent_two || {};
  const grid = node('div', null, 'togetherGrid');

  const schedule = flowCard('CALENDAR / HOME', 'Dates and handoffs');
  const familyDates = [...(kids.parenting_time || []), ...(kids.school_events || []),
    ...(kids.calendar || [])].filter(row => row && (row.title || row.name) && Number(row.start) > 0)
    .sort((a, b) => Number(a.start) - Number(b.start));
  togetherRows(schedule, familyDates, insightsData ? 'No dated family events in the current source.' :
    'Loading family calendar sources…', row =>
    [togetherTime(row.start), row.source || row.status].filter(Boolean).join(' · '));
  const personalDates = (home.events || []).filter(row => row.scope === 'personal' &&
    Number(row.start) >= Date.now() / 1000).slice(0, 3);
  if (personalDates.length) {
    schedule.append(node('h3', 'Your personal calendar · private in Home'));
    togetherRows(schedule, personalDates, '', row =>
      [togetherTime(row.start), row.source].filter(Boolean).join(' · '));
  }
  schedule.append(flowAction('Open Kids calendar', () => showHomeView('Personal', 'personal', 'Kids')));
  grid.append(schedule);

  const plans = flowCard('PRIVATE PREVIEW / HOME', 'Your Home follow-ups');
  togetherRows(plans, [...(parent_two.tasks || []), ...(kids.review || [])],
    insightsData ? 'No family follow-ups in the current source.' : 'Loading family follow-ups…',
    row => [row.detail, row.status, row.source].filter(Boolean).join(' · '));
  const open = (home.tasks || []).filter(row => row.scope === 'personal' && !row.done).length;
  plans.append(node('p', `${open} open personal follow-up${open === 1 ? '' : 's'} in Home. Review before sharing.`));
  plans.append(flowAction('Open Home follow-ups', () => showHomeView('Inbox', 'personal')));
  grid.append(plans);

  const meals = flowCard('MEALS / PANTRY', 'Plan food together');
  meals.append(flowAction('Plan my meal',()=>togetherMealCompose(),true),
    flowAction('Recipes for one',()=>send('kitchen',{page:'recipes',diners:'solo'})),
    flowAction('Recipes with the children',()=>send('kitchen',{page:'recipes',diners:'kids'})));
  const householdMeals=(togetherPlans||[]).filter(row=>row.kind==='meal')
    .sort((a,b)=>a.day.localeCompare(b.day)||b.id-a.id).slice(0,10);
  if(householdMeals.length)meals.append(node('h3','Meals saved in Home'));
  for(const row of householdMeals)meals.append(insightRow(row.title,
    [row.day,row.meal_slot,row.meal_for,row.meal_visibility==='private'?'Only me':'Both parents',
      row.status==='posted'?'Planned':row.status,'by '+row.author].filter(Boolean).join(' · ')));
  if(!togetherPlans)meals.append(note('Loading your Home meal plan…'));
  const saved = kids.meals;
  if (saved?.available) {
    const slots = (saved.kids_slots || []).slice(0, 4);
    if (!slots.length) meals.append(note('No dated kids’ meals saved in the planner.'));
    for (const row of slots) meals.append(insightRow(
      [row.date, row.child].filter(Boolean).join(' · ') || 'Planned meal',
      [ ...(row.meals || []), row.source === 'ofw-report' ? 'OFW report' : 'Manual plan' ].join(' · ')));
    const recipes = (saved.recipes || []).slice(0, 3);
    if (recipes.length) meals.append(node('h3', 'Saved dinner choices'));
    for (const row of recipes) meals.append(insightRow(row.title || 'Recipe',
      row.servings ? `${row.servings} servings` : 'Saved recipe'));
  } else meals.append(note(insightsData ? 'Meal planner data is unavailable in this source.' :
    'Loading meal planner data…'));
  if (home.kitchenAvailable) {
    const actions = node('div', null, 'flowActions');
    actions.append(flowAction('Plan dinners', () => send('kitchen', {page:'recipes',diners:'kids'})),
      flowAction('Check pantry', () => send('kitchen', {page:'inventory'})),
      flowAction('Pickup', () => send('kitchen', {page:'pickup'})));
    meals.append(actions);
  } else meals.append(note('Meals & pantry is not installed or available in Home.'));
  meals.append(flowAction('Kids school meals', () => showHomeView('Personal', 'personal', 'Kids')));
  grid.append(meals);

  host.append(grid);

  const coverage = node('p', null, 'togetherCoverage');
  coverage.textContent = insightsError || (insightsData ?
    `Family source checked ${insightsLoadedAt ? new Date(insightsLoadedAt).toLocaleTimeString('en-US', {hour:'numeric', minute:'2-digit'}) : 'in Home'}.` :
    'Family source has not loaded yet.');
  host.append(coverage);
}
