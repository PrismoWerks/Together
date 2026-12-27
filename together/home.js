'use strict';
const $=id=>document.getElementById(id);
const state={data:null,csrf:'',profile:'family',view:'calendar',day:'',mealWeek:'',
  mode:'month',
  scheduleDays:window.matchMedia('(max-width:750px)').matches?1:3,busy:false,
  supperlist:null,supperlistLoading:false,mealRequestKey:''};
const names={family:'Family',parent_one:'Parent One',parent_two:'Parent Two',
  child_one:'Child One',child_two:'Child Two'};
const spanishDays={Monday:'lunes',Tuesday:'martes',Wednesday:'miércoles',Thursday:'jueves',
  Friday:'viernes',Saturday:'sábado',Sunday:'domingo'};
function date(day){return new Date(day+'T12:00:00Z')}
function shift(day,n){const d=date(day);d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10)}
function monday(day){return shift(day,-((date(day).getUTCDay()+6)%7))}
function moveMonth(day,n){const d=date(day);return new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+n,1)).toISOString().slice(0,10)}
function label(day,options){return new Intl.DateTimeFormat('en-US',{timeZone:'UTC',...options}).format(date(day))}
function today(){const p=new Intl.DateTimeFormat('en-US',{year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
  const part=k=>p.find(x=>x.type===k).value;return [part('year'),part('month'),part('day')].join('-')}
function node(tag,text='',className=''){const n=document.createElement(tag);n.textContent=text;if(className)n.className=className;return n}
function button(text,click){const b=node('button',text);b.type='button';b.onclick=click;return b}
function meetLink(value){try{const url=new URL(value);return url.origin==='https://meet.google.com'&&
  /^\/[a-z]{3}-[a-z]{4}-[a-z]{3}\/?$/.test(url.pathname)?url.origin+url.pathname:null}catch{return null}}
function joinMeet(value){const a=node('a','Join Google Meet ↗','meetLink');a.href=meetLink(value);
  a.target='_blank';a.rel='noopener noreferrer';return a}
function applyView(scroll=false){
  const kid=state.profile!=='family',view=kid?'calendar':state.view;
  $('calendar').hidden=view!=='calendar';$('plansSection').hidden=view!=='calendar'||kid;
  $('schedulingSection').hidden=view!=='scheduling'||kid;
  $('familyRecordsSection').hidden=view!=='essentials'||kid;
  $('learning').hidden=!kid;
  $('mealsSection').hidden=view!=='meals'||kid;
  for(const id of ['postsSection','notesSection'])$(id).hidden=view!=='messages'||kid;
  if(view!=='messages')$('writeChildSection').hidden=true;
  for(const id of ['archiveSection','accountSection','purposeSection'])$(id).hidden=view!=='more'||kid;
  $('invitePanel').hidden=view!=='more'||kid||state.data?.user?.username!=='parent_one';
  for(const link of document.querySelectorAll('#adultNav .railItem')){
    if(link.dataset.view===view)link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
  if(scroll)window.scrollTo({top:0,behavior:'smooth'});
}
function showView(view,scroll=true){
  state.view=view;applyView(scroll);
  if(view==='meals'&&state.data&&state.profile==='family')loadSupperlist();
}
async function loadSupperlist(){
  if(state.supperlistLoading)return;
  state.supperlistLoading=true;
  try{
    const start=monday(state.mealWeek||today());
    state.supperlist=await request(`/api/home/supperlist?from=${start}&to=${shift(start,34)}`);
  }catch(error){state.supperlist={connected:true,error:error.message}}
  finally{state.supperlistLoading=false;drawMeals()}
}
function startPlan(kind='event',day=state.day){
  showView('calendar',false);
  $('planComposer').hidden=false;
  const form=$('planForm');form.elements.kind.value=kind;form.elements.day.value=day;
  form.querySelector('details').open=kind==='meet_call';
  $('planComposer').scrollIntoView({behavior:'smooth',block:'start'});
  form.elements.title.focus({preventScroll:true});
}
function startMeal(day=state.day,slot='dinner'){
  showView('meals',false);
  $('mealComposer').hidden=false;
  const form=$('mealForm');form.elements.day.value=day;form.elements.meal_slot.value=slot;
  state.mealRequestKey='';
  $('mealComposer').scrollIntoView({behavior:'smooth',block:'start'});
  form.elements.title.focus({preventScroll:true});
}
function openPlan(row){
  showView(row.kind==='meal'?'meals':row.kind==='note'?'messages':'calendar',false);
  if(row.kind==='meal')$('mealDrawer').open=true;
  else if(row.kind!=='note')$('plansDrawer').open=true;
  const target=$('together-plan-'+row.id);
  if(!target)return;
  target.scrollIntoView({behavior:'smooth',block:'center'});
  target.focus({preventScroll:true});
}
parentSession.watch(()=>!!state.data);
async function request(path,method='GET',payload){
  const options={method,credentials:'same-origin',headers:{}};
  if(payload!==undefined){options.headers['Content-Type']='application/json';options.body=JSON.stringify(payload)}
  if(method!=='GET'&&path!=='/api/login'&&path!=='/api/setup'&&path!=='/api/home/accept-invite')
    options.headers['X-Together-CSRF']=state.csrf;
  const response=await fetch(path,options);const data=await response.json();
  if(response.status===401&&state.data)parentSession.leave();
  if(!response.ok)throw Object.assign(new Error(data.error||'Request failed.'),{status:response.status});
  if(['/api/login','/api/logout','/api/setup','/api/home/accept-invite','/api/recovery/reset'].includes(path))
    parentSession.changed();
  return data;
}
function visibleEvents(){const rows=state.data?.calendar||[];
  const query=$('calendarSearch').value.trim().toLowerCase();
  return rows.filter(row=>{
    if(state.profile.startsWith('child_')&&
       !['Kids calendar','Parenting schedule','Together rotation'].includes(row.source))return false;
    if(state.profile!=='family'&&(row.source==='Together'||
        (row.child&&row.child.toLowerCase()!==state.profile)))return false;
    if(row.child==='child_one'&&!$('filterChildOne').checked)return false;
    if(row.child==='child_two'&&!$('filterChildTwo').checked)return false;
    if((row.kind==='meal'||row.source==='Meals & pantry')&&!$('filterMeals').checked)return false;
    return !query||[row.title,row.detail,row.location,row.source].some(value=>
      String(value||'').toLowerCase().includes(query));
  })}
function calendarTone(row){
  if(row.status==='proposed')return 'toneProposal';
  if(row.kind==='meal'||row.source==='Meals & pantry')return 'toneMeal';
  if(row.source==='Parenting schedule'||row.source==='Together rotation')return 'toneParenting';
  if(row.child==='child_one')return 'toneChildOne';
  if(row.child==='child_two')return 'toneChildTwo';
  return 'toneSchool';
}
function eventTitle(row){return row.source==='Together rotation'?
  `Overnight with ${names[row.owner]||row.title}`:row.title}
function scheduleCard(row,day){
  const card=button('',()=>{
    if(row.request_id){openSchedule(row.request_id);return}
    if(row.source==='Together'&&Number.isInteger(row.id))openPlan(row);
    else{state.day=day;state.mode='day';drawCalendar()}
  });
  card.className=`scheduleEvent ${calendarTone(row)}`;
  card.append(node('strong',eventTitle(row)),node('small',
    [row.start_time,row.child,row.source].filter(Boolean).join(' · ')));
  return card;
}
function drawSchedule(start,events){
  const host=$('scheduleList');host.replaceChildren();
  host.style.setProperty('--schedule-days',String(state.scheduleDays));
  for(let index=0;index<state.scheduleDays;index++){
    const day=shift(start,index),rows=events.filter(row=>row.date===day)
      .sort((a,b)=>(a.start_time||'').localeCompare(b.start_time||''));
    const column=node('section','', 'scheduleColumn');
    column.append(node('h3',label(day,{weekday:'long',month:'short',day:'numeric'})));
    const untimed=rows.filter(row=>!/^\d{2}:\d{2}$/.test(row.start_time||''));
    const allDay=node('div','', 'scheduleAllDay');
    allDay.append(node('small','All day / no time'));
    if(!untimed.length)allDay.append(node('p','Nothing without a time.'));
    for(const row of untimed)allDay.append(scheduleCard(row,day));
    column.append(allDay);
    const timeline=node('div','', 'scheduleTimeline');
    for(let hour=6;hour<=22;hour++){
      const mark=node('span',`${hour%12||12}${hour<12?' AM':' PM'}`,'scheduleHour');
      mark.style.top=((hour-6)*48)+'px';timeline.append(mark);
    }
    const timed=rows.filter(row=>/^\d{2}:\d{2}$/.test(row.start_time||''))
      .map(row=>({row,start:Number(row.start_time.slice(0,2))*60+Number(row.start_time.slice(3)),
        end:row.end_time?Number(row.end_time.slice(0,2))*60+Number(row.end_time.slice(3)):0}));
    const inRange=timed.filter(item=>item.start>=360&&item.start<1320)
      .sort((a,b)=>a.start-b.start);
    const laneEnds=[];
    for(const item of inRange){
      let lane=laneEnds.findIndex(end=>end<=item.start);
      if(lane<0){lane=laneEnds.length;laneEnds.push(0)}
      item.lane=lane;laneEnds[lane]=Math.max(item.end,item.start+45);
    }
    const laneCount=Math.max(1,laneEnds.length);
    for(const item of inRange){
      const card=scheduleCard(item.row,day);
      card.style.top=((item.start-360)*.8+3)+'px';
      card.style.height=(Math.max(42,(Math.min(item.end||item.start+60,1320)-item.start)*.8-5))+'px';
      card.style.left=`calc(48px + (100% - 56px) * ${item.lane} / ${laneCount})`;
      card.style.width=`calc((100% - 56px) / ${laneCount} - 4px)`;
      timeline.append(card);
    }
    column.append(timeline);
    const outside=timed.filter(item=>item.start<360||item.start>=1320);
    if(outside.length){const group=node('div','', 'scheduleAllDay');
      group.append(node('small','Other times'));
      for(const item of outside)group.append(scheduleCard(item.row,day));
      column.append(group);
    }
    host.append(column);
  }
}
function drawCalendar(){
  const month=state.mode==='month'&&state.profile==='family';
  const schedule=state.mode==='schedule'&&state.profile==='family';
  const single=state.mode==='day'&&state.profile==='family';
  const start=month?monday(state.day.slice(0,7)+'-01'):schedule||single?state.day:monday(state.day);
  const events=visibleEvents(),step=month?'month':schedule?`${state.scheduleDays} day${state.scheduleDays===1?'':'s'}`:single?'day':'week';
  $('previous').setAttribute('aria-label','Previous '+step);
  $('next').setAttribute('aria-label','Next '+step);
  $('calendarTitle').textContent=month?label(state.day,{month:'long',year:'numeric'}):
    single?label(state.day,{weekday:'long',month:'long',day:'numeric'}):
    schedule&&state.scheduleDays===1?'Schedule · '+label(start,{weekday:'long',month:'short',day:'numeric'}):
    (schedule?'Schedule · ':'')+label(start,{month:'short',day:'numeric'})+' – '+
    label(shift(start,schedule?state.scheduleDays-1:6),{month:'short',day:'numeric'});
  $('calendarHint').textContent=schedule?'Tap an event to see its plan.':single?'Plans and meals for this day.':
    'Pick a day to see its plans and meals.';
  $('jumpDate').value=state.day;
  $('days').replaceChildren();
  $('days').classList.toggle('month',month);
  $('days').classList.toggle('weekList',!month&&!schedule&&!single);
  $('week').setAttribute('aria-pressed',String(!month&&!schedule&&!single));
  $('month').setAttribute('aria-pressed',String(month));
  $('schedule').setAttribute('aria-pressed',String(schedule));
  $('dayView').setAttribute('aria-pressed',String(single));
  $('scheduleSpan').hidden=!schedule;$('scheduleSpan').value=String(state.scheduleDays);
  $('calendarBody').hidden=schedule;$('scheduleList').hidden=!schedule;
  $('days').hidden=single;
  $('calendarBody').classList.toggle('dayMode',single);
  const upcoming=events.filter(row=>row.date>=today()&&row.source!=='Together rotation')
    .sort((a,b)=>a.date.localeCompare(b.date));
  const waiting=(state.data?.plans||[]).filter(row=>row.status==='proposed'&&
    row.author!==state.data?.user?.username);
  const selectedRows=events.filter(row=>row.date===state.day);
  $('calendarSummary').replaceChildren();
  const overnight=selectedRows.find(row=>row.source==='Together rotation');
  if(overnight){const tile=node('div','','summaryTile');
    tile.append(node('small','Regular overnight'),node('strong',names[overnight.owner]||overnight.title));
    $('calendarSummary').append(tile)}
  if(waiting.length&&state.profile==='family'){
    const tile=node('div','', 'summaryTile needsAnswer');
    tile.append(node('small','Needs your answer'),
      button(`${waiting.length} plan${waiting.length===1?'':'s'} to review →`,()=>openPlan(waiting[0])));
    $('calendarSummary').append(tile);
  }else if(!selectedRows.length&&upcoming.length){
    const tile=node('div','', 'summaryTile');
    tile.append(node('small','Next up'),button(`${label(upcoming[0].date,{month:'short',day:'numeric'})} · ${eventTitle(upcoming[0])} →`,()=>{
      state.day=upcoming[0].date;drawCalendar();}));
    $('calendarSummary').append(tile);
  }
  if(schedule){
    drawSchedule(start,events);
    return;
  }
  for(let i=0;i<(single?0:month?42:7);i++){
    const day=shift(start,i),dayEvents=events.filter(row=>row.date===day);
    const regular=dayEvents.find(row=>row.source==='Together rotation');
    const activities=dayEvents.filter(row=>row.source!=='Together rotation');
    const count=dayEvents.length;
    const b=button('',()=>{state.day=day;drawCalendar()});b.className=month?'day':'day weekDay';
    b.setAttribute('aria-label',label(day,{weekday:'long',month:'long',day:'numeric'})+`, ${count} plans`);
    b.setAttribute('aria-pressed',String(day===state.day));
    b.classList.toggle('outsideMonth',month&&day.slice(0,7)!==state.day.slice(0,7));
    b.classList.toggle('isToday',day===today());
    b.append(node('span',label(day,{weekday:month?'short':'long'})),node('strong',String(date(day).getUTCDate())));
    if(regular)b.append(node('small',names[regular.owner]||regular.title,
      `overnightBadge ${regular.owner==='parent_two'?'parentTwo':''}`));
    for(const row of activities.slice(0,month?2:99))b.append(node('small',
      (!month&&row.start_time?labelTime(row.start_time)+' · ':'')+eventTitle(row),
      `eventChip ${calendarTone(row)}`));
    if(activities.length>(month?2:99))b.append(node('small',
      `+${activities.length-(month?2:99)} more`,'moreEvents'));
    $('days').append(b);
  }
  $('agenda').replaceChildren(node('h2',label(state.day,{weekday:'long',month:'long',day:'numeric'})));
  if(state.profile==='family'){
    const actions=node('div','', 'dayActions');
    actions.append(button('+ Add plan',()=>startPlan('event',state.day)),
      button('+ Plan meal',()=>startMeal(state.day)));
    $('agenda').append(actions);
  }
  const selected=selectedRows;
  if(!selected.length)$('agenda').append(node('p','Nothing planned for this day.'));
  for(const row of selected){const item=node('div','', `event ${calendarTone(row)}`);item.append(node('strong',eventTitle(row)),
    node('small',eventDetails(row)));
    if(row.status==='agreed'&&meetLink(row.location))item.append(joinMeet(row.location));
    if(row.source==='Together'&&Number.isInteger(row.id))item.append(button('Open plan',()=>openPlan(row)));
    $('agenda').append(item)}
  if($('planForm')&&state.profile==='family')$('planForm').elements.day.value=state.day;
  if($('mealForm')&&state.profile==='family')$('mealForm').elements.day.value=state.day;
}
function eventDetails(row){return [mealSlotNames[row.meal_slot],mealForNames[row.meal_for],
  row.start_time?(row.start_time+(row.end_time?'–'+row.end_time:'')):'',
  row.location,row.status==='proposed'?'Proposed · awaiting answer':row.status,
  row.child,...(row.meals||[]),row.detail,state.profile==='family'?row.source:''].filter(Boolean).join(' · ')}
function labelTime(value){const [hours,minutes]=value.split(':').map(Number);
  return `${hours%12||12}${minutes?':'+String(minutes).padStart(2,'0'):''}${hours<12?'am':'pm'}`}
const mealSlotNames={breakfast:'Breakfast',lunch:'Lunch',dinner:'Dinner',snack:'Snack'};
const mealForNames={self:'My household',family:'Everyone together',children:'Child One and Child Two with me',
  child_one:'Child One with me',child_two:'Child Two with me'};
function planCard(row){
    const card=node('article','', 'plan');
    card.id='together-plan-'+row.id;card.tabIndex=-1;
    card.append(node('strong',row.title),node('small',
      [row.day,mealSlotNames[row.meal_slot],mealForNames[row.meal_for],
        row.start_time?(row.start_time+(row.end_time?'–'+row.end_time:'')):'',
        row.location,row.kind,row.meal_visibility==='private'?'Only me':'Both parents',
        row.status==='posted'&&row.kind==='meal'?'Planned':row.status,
        'by '+(names[row.author]||row.author),
        row.decided_by?'answered by '+(names[row.decided_by]||row.decided_by):'',
        row.done_by?'finished by '+(names[row.done_by]||row.done_by):''].filter(Boolean).join(' · ')));
    if(row.detail)card.append(node('p',row.detail));
    if(row.grocery_items)card.append(node('p','Groceries: '+row.grocery_items,'mealGroceries'));
    if(row.status==='agreed'&&meetLink(row.location))card.append(joinMeet(row.location));
    if(row.status==='agreed'&&row.kind==='event'&&row.day){
      const draft=googleCalendarDraft({id:row.id,type:'change',title:row.title,start_day:row.day,end_day:row.day,
        start_time:row.start_time,end_time:row.end_time,proposed_plan:row.detail||row.title,
        exchange_place:meetLink(row.location)?'':row.location});
      const link=externalLink('Review in my Google Calendar ↗',draft);
      card.append(link);
    }
    const actions=node('div','', 'planActions');
    if(row.status==='proposed'&&row.author!==state.data.user.username){
      for(const [caption,agree] of [['Agree',true],['Decline',false]])actions.append(button(caption,async()=>{
        try{await request('/api/home/plan-decision','POST',{id:row.id,agree});await load()}
        catch(error){$('error').textContent=error.message}}));
    }
    if(row.kind==='task'&&row.status==='agreed')actions.append(button('Mark done',async()=>{
      try{await request('/api/home/plan-complete','POST',{id:row.id});await load()}
      catch(error){$('error').textContent=error.message}}));
    if(actions.children.length)card.append(actions);
    for(const reply of row.replies||[]){const line=node('p','', 'reply');
      line.append(node('small',[names[reply.author]||reply.author,
        reply.created_at?new Date(reply.created_at*1000).toLocaleString():''].filter(Boolean).join(' · ')),
        document.createTextNode(reply.body));card.append(line)}
    const form=node('form','', 'replyForm'),input=node('input');input.maxLength=600;
    input.placeholder='Reply to both parents';input.setAttribute('aria-label','Reply to '+row.title);
    const send=node('button','Reply');send.type='submit';
    form.append(input,send);form.onsubmit=async event=>{event.preventDefault();
      try{await request('/api/home/plan-reply','POST',{id:row.id,body:input.value});await load()}
      catch(error){$('error').textContent=error.message}};card.append(form);
    return card;
}
function drawPlans(){
  const host=$('plans'),notes=$('notes'),pending=$('needsAnswer');
  host.replaceChildren();notes.replaceChildren();pending.replaceChildren();
  const rows=(state.data?.plans||[]).filter(row=>row.kind!=='meal');
  const plans=rows.filter(row=>row.kind!=='note');
  const messages=rows.filter(row=>row.kind==='note');
  for(const row of plans)host.append(planCard(row));
  for(const row of messages)notes.append(planCard(row));
  if(!plans.length)host.append(node('p','No plans yet. Choose a day and add one.'));
  if(!messages.length)notes.append(node('p','No notes yet. Write the first one above.'));
  const waiting=plans.filter(row=>row.status==='proposed'&&row.author!==state.data.user.username);
  if(waiting.length){
    const item=node('div','', 'answerPrompt');
    item.append(node('strong',`${waiting.length} plan${waiting.length===1?'':'s'} need your answer`),
      button('Review now',()=>openPlan(waiting[0])));
    pending.append(item);
  }
  $('plansDrawer').querySelector('summary').textContent=`See all plans (${plans.length})`;
}
function fillMealSlot(day,slot,title=''){
  state.day=day;drawCalendar();
  startMeal(day,slot);
  const form=$('mealForm');
  form.elements.title.value=title;form.elements.meal_for.value='self';
  form.elements.meal_visibility.value='private';
}
function drawMealWeek(plans){
  if(!state.mealWeek)state.mealWeek=monday(today());
  const start=state.mealWeek;
  const supperlistSlots=state.data?.user?.username==='parent_one'?
    (state.data?.meals?.kids_slots||[]):[];
  const connectedMeals=state.supperlist?.connected?state.supperlist.meals||[]:[];
  $('mealWeekTitle').textContent='Week of '+label(start,{month:'long',day:'numeric',year:'numeric'});
  const nav=$('mealWeekNav');nav.replaceChildren(
    button('←',()=>{state.mealWeek=shift(start,-7);drawMealWeek(plans);loadSupperlist()}),
    button('This week',()=>{state.mealWeek=monday(today());drawMealWeek(plans);loadSupperlist()}),
    button('→',()=>{state.mealWeek=shift(start,7);drawMealWeek(plans);loadSupperlist()}));
  nav.children[0].setAttribute('aria-label','Previous meal week');
  nav.children[2].setAttribute('aria-label','Next meal week');
  const grid=$('mealWeekGrid');grid.replaceChildren();
  for(let index=0;index<7;index++){
    const day=shift(start,index),card=node('article','', 'mealDay');
    card.append(node('h4',label(day,{weekday:'short',month:'short',day:'numeric'})));
    const entries=node('div','', 'mealEntries');
    for(const slot of ['breakfast','lunch','dinner','snack']){
      for(const row of connectedMeals.filter(item=>item.day===day&&item.slot===slot)){
        const item=node('div','', 'mealEntry');
        item.append(node('small',mealSlotNames[slot]),node('strong',row.title),
          node('em',row.visibility==='private'?'Supperlist · only me':
            `Supperlist · ${row.status==='proposed'?'awaiting answer':row.status}`));
        entries.append(item);
      }
      for(const row of plans.filter(item=>item.day===day&&(item.meal_slot||'dinner')===slot)){
        const item=node('div','', 'mealEntry');
        item.append(node('small',mealSlotNames[slot]),node('strong',row.title),
          node('em',row.meal_visibility==='private'?'Only me':'Both parents'));
        entries.append(item);
      }
      for(const row of supperlistSlots.filter(item=>item.date===day)){
        for(const meal of row.meals||[]){
          if(!String(meal).toLowerCase().includes(slot))continue;
          const item=node('div','', 'mealEntry');
          item.append(node('small',mealSlotNames[slot]),
            node('strong',[row.child,meal].filter(Boolean).join(' · ')),
            node('em','Supperlist · only me'));
          entries.append(item);
        }
      }
    }
    if(!entries.children.length)entries.append(node('span','Nothing planned yet','mealEmpty'));
    card.append(entries,button('+ Plan meal',()=>fillMealSlot(day,'dinner')));
    grid.append(card);
  }
}
function drawMeals(){
  const planned=$('mealPlan');planned.replaceChildren();
  const mealsPlanned=(state.data?.plans||[]).filter(row=>row.kind==='meal')
    .sort((a,b)=>a.day.localeCompare(b.day)||b.id-a.id);
  const pending=mealsPlanned.filter(row=>row.status==='proposed'&&
    row.author!==state.data.user.username);
  $('mealNeedsAnswer').replaceChildren();
  if(pending.length){
    const item=node('div','', 'answerPrompt');
    item.append(node('strong',`${pending.length} meal plan${pending.length===1?'':'s'} need your answer`),
      button('Review now',()=>openPlan(pending[0])));
    $('mealNeedsAnswer').append(item);
  }
  drawMealWeek(mealsPlanned);
  $('mealDrawer').querySelector('summary').textContent=`See saved meal plans (${mealsPlanned.length})`;
  planned.append(node('h3','Your meal plans'));
  if(!mealsPlanned.length)planned.append(node('p','No meals planned yet. Choose a date and meal above.'));
  for(const row of mealsPlanned.slice(0,30))planned.append(planCard(row));
  const host=$('meals');host.replaceChildren();
  const owner=state.data?.user?.username;
  const meals=owner==='parent_one'?(state.data?.meals||{}):{};
  const actions=$('supperlistActions');actions.replaceChildren();
  $('storePreferences').hidden=owner==='parent_one';
  const connected=state.supperlist?.connected&&!state.supperlist?.error;
  const connectionError=state.supperlist?.error;
  const hostedElsewhere=state.supperlist?.hosted_elsewhere;
  const privateChoice=$('mealForm').elements.meal_visibility.querySelector('option[value="private"]');
  privateChoice.disabled=!!hostedElsewhere;
  if(hostedElsewhere&&$('mealForm').elements.meal_visibility.value==='private')
    $('mealForm').elements.meal_visibility.value='shared';
  const summary=$('supperlistSummary');summary.replaceChildren();
  summary.append(node('strong',connected?
    `Supperlist: ${state.supperlist.display_name||state.supperlist.username||'connected'}`:
    connectionError?'Supperlist needs attention':hostedElsewhere?
      'Private meals stay with you':'Supperlist is not connected'));
  summary.append(node('span',connectionError||(hostedElsewhere?
    'This shared server accepts shared meal plans. Use Supperlist on a device you control for private plans.':
    connected?
    (state.supperlist.can_write?
      'Private meal plans save to your Supperlist account. Shared plans are still kept in Together.':
      'Meal saving needs a new Supperlist connection code with write permission.'):
    'Connect your Supperlist account to save private meals there.')));
  if(!hostedElsewhere)summary.append(button(connectionError?'Retry':connected?'View connection':'Connect Supperlist',()=>
      connectionError?loadSupperlist():
      $('supperlistPanel').scrollIntoView({behavior:'smooth',block:'start'})));
  if(connected){
    actions.append(node('strong',
      `Connected as ${state.supperlist.display_name||state.supperlist.username||'Supperlist account'}`,
      'pluginStatus'));
    actions.append(node('p','These meals come directly from your Supperlist account. Your pantry and cart stay there.','finePrint'));
    actions.append(button('Disconnect from Together',async()=>{
      try{await request('/api/home/supperlist/disconnect','POST',{});
        state.supperlist={connected:false};drawMeals()}
      catch(error){$('supperlistStatus').textContent=error.message}
    }));
  }else if(!hostedElsewhere){
    actions.append(node('strong',connectionError?'Supperlist connection needs attention':
      'Connect your Supperlist account','pluginStatus'));
    const signIn=node('a','Sign in to Supperlist to get a code ↗','downloadButton');
    signIn.href='http://127.0.0.1:8766/login.html';signIn.target='_blank';
    signIn.rel='noopener noreferrer';actions.append(signIn);
    const form=node('form','','supperlistConnect');
    const code=node('input');code.name='code';code.required=true;
    code.placeholder='One-use connection code';code.setAttribute('aria-label','Supperlist connection code');
    const connectButton=button('Connect');connectButton.type='submit';
    form.append(code,connectButton);
    form.onsubmit=async event=>{event.preventDefault();
      if(!code.value.trim()){code.reportValidity();return}
      try{await request('/api/home/supperlist/connect','POST',{code:code.value.trim()});
        code.value='';await loadSupperlist()}
      catch(error){$('supperlistStatus').textContent=error.message}
    };actions.append(form);
    actions.append(node('p',state.supperlist?.error||
      'Your Supperlist sign-in is separate. Together gets only the meal permission you approve.','finePrint'));
  }
  if(connected){
    const recipes=state.supperlist.recipes||[],dated=state.supperlist.meals||[];
    host.append(node('h3','Saved recipes and portions'));
    if(!recipes.length)host.append(node('p','No recipe choices saved in Supperlist yet.'));
    for(const row of recipes){
      const item=node('div','', 'mealRow');
      item.append(node('strong',row.title),node('small',`${row.servings} servings · Supperlist`));host.append(item);
    }
    host.append(node('h3','Dated Supperlist meals'));
    if(!dated.length)host.append(node('p','No dated meals in this range yet.'));
    for(const row of dated){
      const item=node('div','', 'mealRow');
      item.append(node('strong',row.title),node('small',
        [row.day,mealSlotNames[row.slot],row.visibility==='private'?'Only me':
          `Shared · ${row.status==='proposed'?'awaiting answer':row.status}`].join(' · ')));
      if(row.detail)item.append(node('p',row.detail));
      if(row.grocery_items)item.append(node('p','Groceries: '+row.grocery_items,'mealGroceries'));
      host.append(item);
    }
  }else if(hostedElsewhere)host.append(node('p','Private Supperlist meals stay on your own device. Shared meal proposals appear in the week above.'));
  else if(connectionError)host.append(node('p',connectionError));
  else if(!meals.available)host.append(node('p',owner==='parent_one'?
    'The earlier local Supperlist summary is unavailable.':
    'No Supperlist account is connected yet.'));
  else{
  const slots=meals.kids_slots||[],recipes=meals.recipes||[];
  if(!slots.length&&!recipes.length)host.append(node('p','No edited Supperlist choices or dated meals are saved yet. Starter recipe choices stay in Supperlist until you change its plan.'));
  for(const row of slots.slice(0,8))host.append(node('div',
    [row.date,row.child,...(row.meals||[])].filter(Boolean).join(' · '),'mealRow'));
  if(recipes.length)host.append(node('h3','Saved recipes'));
  for(const row of recipes.slice(0,8)){
    const recipe=node('div','', 'mealRow');
    recipe.append(node('strong',row.title),node('small',row.servings?`${row.servings} servings`:'Saved recipe'));
    recipe.append(button('Put on calendar',()=>fillMealSlot(state.day,'dinner',row.title)));
    host.append(recipe);
  }
  }
  const store=state.data?.pickup_store||'';
  $('storeForm').elements.store.value=store;
  const links={jewel:['Jewel-Osco pickup','https://www.jewelosco.com/lp/curbside-pickup.3272.html'],
    target:['Target pickup','https://www.target.com/c/order-pickup/-/N-ng0a0'],
    walmart:['Walmart pickup','https://www.walmart.com/']};
  const storeLink=$('storeLink');storeLink.replaceChildren();
  if(links[store]){
    const link=node('a','Open '+links[store][0]+' ↗','meetLink');
    link.href=links[store][1];link.target='_blank';link.rel='noopener noreferrer';
    storeLink.append(link,node('p','Sign in at the retailer yourself. Together does not access your account or place an order.','finePrint'));
  }
}
function drawPosts(){
  $('posts').replaceChildren();
  for(const post of state.data?.posts||[]){
    const card=node('article','', 'post');
    const status=post.state==='pending_parent'?'Waiting for the other parent':
      post.state==='approved'?'Approved for child':post.state==='declined'?'Not delivered':'From child';
    card.append(node('small',`${names[post.author]||post.author} → ${names[post.child]} · ${status}`));
    if(post.body)card.append(node('p',post.body));
    if(post.image){const image=node('img');image.src=post.image;image.alt='Family picture or drawing';card.append(image)}
    if(post.state==='pending_parent'&&post.author!==state.data.user.username){
      for(const [text,approve] of [['Approve for child',true],['Decline',false]])
        card.append(button(text,async()=>{try{await request('/api/home/decide','POST',{id:post.id,approve});await load()}
          catch(error){$('error').textContent=error.message}}));
    }
    $('posts').append(card);
  }
  if(!state.data?.posts?.length)$('posts').append(node('p','No saved notes yet.'));
}
function draw(){
  $('setup').hidden=true;$('login').hidden=true;$('app').hidden=false;$('error').textContent='';
  $('signInName').textContent='You sign in as '+state.data.user.display_name+'.';
  $('status').textContent=state.data.source_available?
    '':
    'Home family sources are unavailable; saved plans and notes may still appear.';
  $('status').hidden=!!state.data.source_available;
  $('profiles').replaceChildren();
  const own=state.data.user.username,plans=state.data.plans||[],posts=state.data.posts||[];
  const counts={calendar:plans.filter(row=>row.kind!=='meal'&&row.status==='proposed'&&row.author!==own).length,
    meals:plans.filter(row=>row.kind==='meal'&&row.status==='proposed'&&row.author!==own).length,
    messages:posts.filter(row=>row.state==='pending_parent'&&row.author!==own).length,
    scheduling:(state.data.schedule_requests||[]).filter(row=>row.type!=='busy'&&row.status==='proposed'&&row.author!==own).length+
      (state.data.rotations||[]).filter(row=>row.status==='proposed'&&row.author!==own).length,
    essentials:(state.data.family_records||[]).filter(row=>row.author!==own&&
      (row.status==='requested'||row.status==='proposed'||row.status==='payment_reported')).length};
  for(const link of document.querySelectorAll('#adultNav .railItem')){
    const name={calendar:'Calendar',scheduling:'Scheduling',meals:'Meals',messages:'Messages',
      essentials:'Essentials',more:'More'}[link.dataset.view];
    link.textContent=name+(counts[link.dataset.view]?` · ${counts[link.dataset.view]}`:'');
  }
  for(const [key,name] of Object.entries(names)){
    const tab=button(name,()=>{state.profile=key;if(key!=='family'){state.mode='week';state.view='calendar'}draw()});tab.setAttribute('aria-pressed',String(state.profile===key));
    $('profiles').append(tab);
  }
  const kid=state.profile!=='family';
  $('adult').hidden=kid;$('adultNav').hidden=kid;$('sharedNote').hidden=true;
  if(kid){
    const weekday=label(state.day,{weekday:'long'});
    $('learning').replaceChildren(node('h2',`${names[state.profile]} · ${weekday} / ${spanishDays[weekday]}`),
      node('p','Count the dots on your week / Cuenta los puntos'),
      node('p','Find something blue / Busca algo azul 🔵'),
      node('small','Parent preview on an unlocked account. Use /kids to pair a child’s tablet.'));
  }else{
    drawPosts();drawPlans();drawMeals();drawFamilyRecords();drawRotations();drawScheduleRequests();
  }
  drawCalendar();
  applyView();
}
async function load(){
  try{const data=await request('/api/home/state');
    if(state.csrf&&state.csrf!==data.csrf){parentSession.leave();return}
    state.data=data;state.csrf=data.csrf;
    Object.assign(names,state.data.parent_names||{});
    if(!state.day)state.day=today();draw()}
  catch(error){if(error.status===401){
      try{const status=await request('/api/setup/status');
        $('setup').hidden=!status.needs_setup;$('login').hidden=!!status.needs_setup;
        $('app').hidden=true}
      catch(statusError){$('error').textContent=statusError.message}
    }
    else $('error').textContent=error.message}
}
$('setupForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  if(values.get('password')!==values.get('again')){
    $('setupStatus').textContent='Passwords do not match.';return}
  try{await request('/api/setup','POST',{display_name:values.get('display_name'),
    password:values.get('password')});form.reset();await load()}
  catch(error){$('setupStatus').textContent=error.message}};
$('loginForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  try{await request('/api/login','POST',{username:values.get('username'),password:values.get('password')});
    form.reset();await load()}catch(error){$('error').textContent=error.message}};
$('recoverPanel').ontoggle=()=>{
  if(!$('recoverPanel').open)return;
  const username=$('loginForm').elements.username.value.trim();
  for(const form of [$('hintForm'),$('recoverForm')])if(!form.elements.username.value)form.elements.username.value=username;
};
$('hintForm').onsubmit=async event=>{event.preventDefault();const values=new FormData(event.currentTarget);
  try{const result=await request('/api/recovery/hint','POST',{username:values.get('username')});
    $('hintResult').textContent=result.hint?`Your hint: ${result.hint}`:'No hint has been saved for this username.'}
  catch(error){$('hintResult').textContent=error.message}};
$('recoverForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  if(values.get('password')!==values.get('again')){
    $('recoverStatus').textContent='Passwords do not match.';return}
  try{await request('/api/recovery/reset','POST',{username:values.get('username'),
    code:values.get('code'),password:values.get('password')});
    $('loginForm').elements.username.value=values.get('username');
    form.reset();
    $('recoverStatus').textContent='Password changed. Sign in above. Your backup code has been used; make a new one after signing in.'}
  catch(error){$('recoverStatus').textContent=error.message}};
$('recoverySetupForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  $('recoveryCodeBox').hidden=true;$('backupCode').textContent='';
  try{const result=await request('/api/home/recovery','POST',{
    current_password:values.get('current_password'),hint:values.get('hint')});
    form.elements.current_password.value='';
    $('backupCode').textContent=result.code;$('recoveryCodeBox').hidden=false;
    $('recoverySetupStatus').textContent='Hint saved. Save this new backup code now; the previous one no longer works.'}
  catch(error){$('recoverySetupStatus').textContent=error.message}};
$('nameForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  try{await request('/api/home/account/name','POST',{
    display_name:values.get('display_name'),current_password:values.get('current_password')});
    form.reset();$('nameStatus').textContent='Sign-in name saved.';await load()}
  catch(error){$('nameStatus').textContent=error.message}};
$('copyBackupCode').onclick=async()=>{
  try{await navigator.clipboard.writeText($('backupCode').textContent);
    $('recoverySetupStatus').textContent='Backup code copied. Keep it somewhere private.'}
  catch{$('recoverySetupStatus').textContent='Select and copy the code shown above.'}
};
$('joinForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  if(values.get('password')!==values.get('again')){
    $('error').textContent='Passwords do not match.';return}
  try{await request('/api/home/accept-invite','POST',{code:values.get('code'),display_name:values.get('display_name'),password:values.get('password')});
    form.reset();await load()}catch(error){$('error').textContent=error.message}};
$('makeInvite').onclick=async()=>{try{const invite=await request('/api/home/invite','POST',{});
    $('inviteCode').textContent=`Code: ${invite.code} · valid for 24 hours. Give this to Parent Two directly.`}
  catch(error){$('inviteCode').textContent=error.message}};
$('postForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  try{await request('/api/home/parent-post','POST',{child:values.get('child'),body:values.get('body')});
    form.reset();$('writeChildSection').hidden=true;
    $('messageStatus').textContent='Saved. The other parent can review it before the child sees it.';await load()}
  catch(error){$('postStatus').textContent=error.message}};
$('parentNoteForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  const recap=values.get('note_type')==='call_recap';
  try{await request('/api/home/plan','POST',{kind:'note',
    title:recap?'Call recap: '+String(values.get('title')).trim():values.get('title'),
    detail:values.get('detail')});
    form.reset();$('parentComposer').hidden=true;
    $('parentNoteStatus').textContent=recap?
      'Call recap posted. The other parent can reply or correct it; this is not an agreement.':
      'Note posted for both parents.';await load()}
  catch(error){$('parentNoteStatus').textContent=error.message}};
$('mealForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  const privateConnected=state.supperlist?.connected&&values.get('meal_visibility')==='private';
  try{if(privateConnected){
      if(state.supperlist.error)throw new Error(state.supperlist.error);
      if(!state.supperlist.can_write)throw new Error('Reconnect Supperlist with meal saving permission.');
      if(!state.mealRequestKey)state.mealRequestKey=crypto.randomUUID();
      await request('/api/home/supperlist/meal','POST',{request_key:state.mealRequestKey,
        meal:{title:values.get('title'),day:values.get('day'),slot:values.get('meal_slot'),
          audience:values.get('meal_for'),visibility:'private',recipe_id:'',
          servings:Number(values.get('servings')),
          detail:values.get('detail'),grocery_items:values.get('grocery_items')}});
      state.mealRequestKey='';form.reset();$('mealComposer').hidden=true;
      $('mealStatus').textContent='Private meal saved in Supperlist.';
      await loadSupperlist();return;
    }
    await request('/api/home/plan','POST',{kind:'meal',title:values.get('title'),
    day:values.get('day'),meal_slot:values.get('meal_slot'),meal_for:values.get('meal_for'),
    meal_visibility:values.get('meal_visibility'),detail:values.get('detail'),
    grocery_items:values.get('grocery_items')});
    form.reset();$('mealComposer').hidden=true;
    $('mealStatus').textContent=values.get('meal_visibility')==='private'?
      'Meal saved privately in Together. Connect Supperlist to save future private meals there.':
      'Shared meal proposal saved in Together for both parents.';
    await load()}catch(error){$('mealStatus').textContent=error.message}};
$('mealForm').oninput=()=>{state.mealRequestKey=''};
$('mealForm').elements.meal_for.onchange=event=>{
  if(event.target.value==='family')$('mealForm').elements.meal_visibility.value='shared';
};
$('storeForm').onsubmit=async event=>{event.preventDefault();const values=new FormData(event.currentTarget);
  try{await request('/api/home/meal-store','POST',{store:values.get('store')});
    $('storeStatus').textContent='Your preferred store was saved in Home.';await load()}
  catch(error){$('storeStatus').textContent=error.message}};
$('planForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,values=new FormData(form);
  const selectedKind=String(values.get('kind'));
  const meet=selectedKind==='meet_call';
  const kind=meet?'event':selectedKind;
  const title=meet?'Google Meet call: '+String(values.get('title')).trim():values.get('title');
  if(meet&&String(values.get('title')).trim().length>102){
    $('planStatus').textContent='Use a shorter title for this call.';return}
  if(meet&&!meetLink(values.get('location'))){$('planStatus').textContent='Paste a Google Meet link, such as https://meet.google.com/abc-defg-hij.';return}
  try{await request('/api/home/plan','POST',{kind,title,
    detail:values.get('detail'),day:values.get('day'),start_time:values.get('start_time'),
    end_time:values.get('end_time'),location:meet?meetLink(values.get('location')):values.get('location')});
    form.reset();$('planComposer').hidden=true;
    $('plansDrawer').open=true;
    $('planStatus').textContent='Plan saved, waiting for the other parent’s answer.';
    await load()}catch(error){$('planStatus').textContent=error.message}};
$('logout').onclick=async()=>{
  try{await request('/api/logout','POST',{});parentSession.leave()}
  catch(error){$('error').textContent='Sign-out failed. '+error.message}
};
$('previous').onclick=()=>{state.day=state.mode==='month'?moveMonth(state.day,-1):
  shift(state.day,state.mode==='schedule'?-state.scheduleDays:state.mode==='day'?-1:-7);drawCalendar()};
$('next').onclick=()=>{state.day=state.mode==='month'?moveMonth(state.day,1):
  shift(state.day,state.mode==='schedule'?state.scheduleDays:state.mode==='day'?1:7);drawCalendar()};
$('today').onclick=()=>{state.day=today();drawCalendar()};
$('jumpDate').onchange=event=>{if(event.target.value){state.day=event.target.value;drawCalendar()}};
$('schedule').onclick=()=>{state.mode='schedule';drawCalendar()};
$('dayView').onclick=()=>{state.mode='day';drawCalendar()};
$('week').onclick=()=>{state.mode='week';drawCalendar()};
$('month').onclick=()=>{state.mode='month';drawCalendar()};
$('scheduleSpan').onchange=event=>{state.scheduleDays=Number(event.target.value);drawCalendar()};
for(const id of ['filterChildOne','filterChildTwo','filterMeals'])$(id).onchange=drawCalendar;
$('calendarSearch').oninput=drawCalendar;
for(const link of document.querySelectorAll('#adultNav .railItem'))link.onclick=event=>{
  event.preventDefault();showView(link.dataset.view);
};
$('calendarAddPlan').onclick=()=>startPlan('event',state.day);
$('calendarAddMeal').onclick=()=>startMeal(state.day);
$('addPlan').onclick=()=>startPlan('event',state.day);
$('cancelPlan').onclick=()=>{$('planComposer').hidden=true};
$('planForm').elements.kind.onchange=event=>{
  if(event.target.value==='meet_call')$('planForm').querySelector('details').open=true;
};
$('addMeal').onclick=()=>startMeal(state.day);
$('cancelMeal').onclick=()=>{$('mealComposer').hidden=true};
$('writeChild').onclick=()=>{
  showView('messages',false);$('writeChildSection').hidden=false;
  $('writeChildSection').scrollIntoView({behavior:'smooth',block:'start'});
  $('postForm').elements.body.focus({preventScroll:true});
};
$('cancelChildNote').onclick=()=>{$('writeChildSection').hidden=true};
$('writeParent').onclick=()=>{
  $('parentComposer').hidden=false;
  $('parentNoteForm').elements.title.focus();
};
$('cancelParentNote').onclick=()=>{$('parentComposer').hidden=true};
function openSchedule(id){
  showView('scheduling');
  const target=$('schedule-request-'+id);
  if(target){target.scrollIntoView({behavior:'smooth',block:'center'});target.focus({preventScroll:true})}
}
function nextRotationMonday(){
  let day=shift(monday(today()),7);
  const latest=(state.data?.rotations||[]).filter(row=>
    row.status==='agreed'||row.status==='superseded')
    .map(row=>row.effective_day).sort().at(-1);
  while(latest&&day<=latest)day=shift(day,7);
  return day;
}
function renderRotationDays(preserve=true){
  const form=$('rotationForm'),host=$('rotationDays'),weeks=Number(form.elements.weeks.value);
  const saved=preserve?[...host.querySelectorAll('select')].map(select=>select.value):[];
  const start=form.elements.effective_day.value||nextRotationMonday();
  host.replaceChildren();
  for(let i=0;i<weeks*7;i++){
    const field=node('label'),day=shift(start,i),select=node('select');
    field.append(node('small',`Week ${Math.floor(i/7)+1} · ${label(day,{weekday:'short',month:'short',day:'numeric'})}`));
    select.setAttribute('aria-label',`Overnight on ${day}`);
    for(const parent of ['parent_one','parent_two'])select.append(new Option(names[parent],parent));
    select.value=saved[i]||((i<7)?'parent_one':'parent_two');
    field.append(select);host.append(field);
  }
}
function rotationPattern(row){
  const days=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'];
  return Array.from({length:row.weeks},(_,week)=>
    `Week ${week+1}: `+days.map((day,index)=>
      `${day} ${names[row.overnights[week*7+index]]||row.overnights[week*7+index]}`).join(' · '));
}
function drawRotations(){
  const host=$('rotationList'),rows=state.data?.rotations||[],own=state.data?.user?.username;
  const pending=rows.find(row=>row.status==='proposed');
  const approved=rows.filter(row=>row.status==='agreed'||row.status==='superseded');
  const current=approved.find(row=>row.effective_day<=today());
  host.replaceChildren();
  if(!rows.length)host.append(node('p','No regular rotation has been agreed yet.'));
  for(const row of rows.filter(item=>item.status==='proposed'||
      (approved.includes(item)&&(item===current||item.effective_day>today())))){
    const card=node('article','','plan');
    card.append(node('strong',row.status==='proposed'?'Proposed rotation':
      row.effective_day>today()?'Upcoming agreed rotation':'Current regular rotation'),
      node('small',`Starts ${row.effective_day} · repeats every ${row.weeks} week${row.weeks===1?'':'s'} · by ${names[row.author]||row.author}`));
    const pattern=node('div','','rotationPattern');
    for(const line of rotationPattern(row))pattern.append(node('p',line));
    card.append(pattern);
    if(row.status==='proposed'){
      card.append(node('p','The current agreed schedule stays in place until the other parent agrees.'));
      if(row.author!==own){const actions=node('div','','planActions');
        actions.append(actionButton('Agree to rotation','/api/home/rotation-response',
          {id:row.id,action:'agree'}),actionButton('Decline','/api/home/rotation-response',
          {id:row.id,action:'decline'},true));card.append(actions)}
    }
    const history=node('details');history.append(node('summary','Decision history'));
    for(const entry of row.events||[])history.append(node('p',[
      names[entry.actor]||entry.actor,entry.action,entry.note,
      new Date(entry.created_at*1000).toLocaleString()].filter(Boolean).join(' · ')));
    card.append(history);host.append(card);
  }
  $('rotationComposer').hidden=!!pending;
  if(pending)$('rotationComposer').open=false;
  if(!$('rotationForm').elements.effective_day.value)
    $('rotationForm').elements.effective_day.value=nextRotationMonday();
  renderRotationDays();
}
function googleCalendarDraft(row){
  const compact=day=>day.replaceAll('-','');
  const start=compact(row.start_day),last=compact(row.end_day||row.start_day);
  const timed=!!(row.start_time&&row.end_time);
  const dates=timed?
    `${start}T${row.start_time.replace(':','')}00/${last}T${row.end_time.replace(':','')}00`:
    `${start}/${compact(shift(row.end_day||row.start_day,1))}`;
  const url=new URL('https://calendar.google.com/calendar/render');
  url.searchParams.set('action','TEMPLATE');url.searchParams.set('dates',dates);
  url.searchParams.set('ctz',Intl.DateTimeFormat().resolvedOptions().timeZone);
  url.searchParams.set('text',row.title|| (row.type==='vacation'?'Agreed vacation':
    row.type==='emergency'?'Agreed urgent schedule change':'Agreed schedule change'));
  url.searchParams.set('details',row.proposed_plan+'\nTogether request #'+row.id+
    '\nReview before saving to your own calendar.');
  if(row.exchange_place)url.searchParams.set('location',row.exchange_place);
  return url.href;
}
function externalLink(label,url){
  const link=node('a',label,'meetLink');link.href=url;link.target='_blank';
  link.rel='noopener noreferrer';return link;
}
function actionButton(label,path,payload,needsNote=false){
  return button(label,async()=>{
    let note='';
    if(needsNote){note=window.prompt('What needs review? Add a short response for the other parent.')||'';
      if(!note.trim())return}
    try{await request(path,'POST',{...payload,note});await load()}
    catch(error){$('error').textContent=error.message}
  });
}
function recordReply(path,id){
  const form=node('form','','replyForm'),input=node('input');
  input.maxLength=500;input.placeholder='Reply to both parents';
  input.setAttribute('aria-label','Reply to this record');
  const send=node('button','Reply');send.type='submit';form.append(input,send);
  form.onsubmit=async event=>{event.preventDefault();
    try{await request(path,'POST',{id,action:'comment',note:input.value});await load()}
    catch(error){$('error').textContent=error.message}};
  return form;
}
function drawScheduleRequests(){
  const host=$('requestList');host.replaceChildren();
  const rows=state.data?.schedule_requests||[],own=state.data?.user?.username;
  for(const row of rows){
    const card=node('article','','plan');card.id='schedule-request-'+row.id;card.tabIndex=-1;
    const type={busy:'Busy time',change:'Schedule change',vacation:'Vacation',
      emergency:'Urgent change'}[row.type];
    card.append(node('strong',type),node('small',[
      row.start_day+(row.end_day!==row.start_day?' through '+row.end_day:''),
      row.start_time?(row.start_time+'–'+row.end_time):'',
      row.type==='busy'?(row.author===own?'My time':'Other parent is busy'):row.child,
      row.status,'by '+(names[row.author]||row.author)].filter(Boolean).join(' · ')));
    if(row.type==='busy'){
      if(row.author===own)card.append(node('p',row.share_busy?
        'Other parent sees only the busy time.':'Only you see this busy time.'));
      if(row.author===own&&row.private_note)card.append(node('p',row.private_note));
    }else{
      if(row.current_plan)card.append(node('p','Current: '+row.current_plan));
      card.append(node('p','Proposed: '+row.proposed_plan));
      if(row.exchange_place||row.driver)card.append(node('p',
        ['Exchange: '+row.exchange_place,row.driver?'Transport: '+row.driver:''].filter(Boolean).join(' · ')));
      if(row.contact)card.append(node('p','Contact: '+row.contact));
      if(row.response_due)card.append(node('small','Requested reply date: '+row.response_due+
        ' · no automatic approval'));
      if(row.conflicts?.length){const list=node('ul','','conflictList');
        for(const conflict of row.conflicts)list.append(node('li',
          conflict.day+': '+conflict.message));
        card.append(node('strong','Check these overlaps'),list)}
      if(row.type==='emergency'&&row.status==='proposed')card.append(node('p',
        'Use your agreed urgent contact method now; this page does not send an alert.','urgentNote'));
      const actions=node('div','','planActions');
      if(row.status==='proposed'&&row.author!==own){
        if(row.type==='emergency'&&!row.acknowledged_by)
          actions.append(actionButton('I saw this','/api/home/schedule-response',
            {id:row.id,action:'acknowledge'}));
        actions.append(actionButton('Agree','/api/home/schedule-response',
          {id:row.id,action:'agree'}),actionButton('Decline','/api/home/schedule-response',
          {id:row.id,action:'decline'},true));
      }else if(row.status==='proposed'&&row.author===own)
        actions.append(actionButton('Withdraw request','/api/home/schedule-response',
          {id:row.id,action:'withdraw'}));
      if(row.status==='agreed')actions.append(externalLink('Review in my Google Calendar ↗',
        googleCalendarDraft(row)));
      if(actions.children.length)card.append(actions);
      if(row.events?.length){const history=node('details');history.append(node('summary','Request history'));
        for(const entry of row.events)history.append(node('p',
          [names[entry.actor]||entry.actor,entry.action,entry.note,
            new Date(entry.created_at*1000).toLocaleString()].filter(Boolean).join(' · ')));
        card.append(history)}
      card.append(recordReply('/api/home/schedule-response',row.id));
    }
    host.append(card);
  }
  if(!rows.length)host.append(node('p','No schedule requests or busy blocks yet.'));
}
function drawFamilyRecords(){
  const host=$('familyRecordList');host.replaceChildren();
  const available=!!state.data?.private_records_available;
  $('privateRecordNotice').textContent=available?
    'Private entries on this local host are visible only in your account view. The computer owner can still access raw storage.':
    'This shared host does not accept private entries for your account. Use a device you control for private notes.';
  for(const form of [$('expenseForm'),$('infoForm'),$('journalForm')]){
    const select=form.elements.visibility,privateOption=select.querySelector('option[value="private"]');
    privateOption.disabled=!available;if(!available&&select.value==='private')select.value='shared';
  }
  const own=state.data?.user?.username;
  for(const row of state.data?.family_records||[]){
    const card=node('article','','plan');
    const type={expense:'Expense',info:'Family information',journal:'Journal',
      handoff:'Exchange handoff'}[row.kind];
    card.append(node('strong',row.title),node('small',[
      type,row.category,row.day,row.at_time,row.status,
      row.visibility==='private'?'Only me':'Both parents',
      'by '+(names[row.author]||row.author)].filter(Boolean).join(' · ')));
    if(row.body)card.append(node('p',row.body));
    if(row.kind==='expense')card.append(node('p',
      `Cost: $${(row.amount_cents/100).toFixed(2)} · Other parent's share: ${row.share_percent}% ($${(row.amount_cents*row.share_percent/10000).toFixed(2)})`));
    if(row.kind==='handoff')card.append(node('p',
      ['Exchange: '+row.place,row.bring?'Bring: '+row.bring:''].filter(Boolean).join(' · ')));
    if(row.link)card.append(externalLink('Open Google document ↗',row.link));
    const actions=node('div','','planActions');
    if(row.kind==='expense'&&row.visibility==='shared'){
      if(row.author!==own&&['requested','disputed'].includes(row.status))
        actions.append(actionButton('Acknowledge','/api/home/family-record-action',
          {id:row.id,action:'acknowledge'}));
      if(row.author!==own&&['requested','acknowledged'].includes(row.status))
        actions.append(actionButton('Dispute','/api/home/family-record-action',
          {id:row.id,action:'dispute'},true));
      if(row.author!==own&&['requested','acknowledged','disputed'].includes(row.status))
        actions.append(actionButton('Report payment','/api/home/family-record-action',
          {id:row.id,action:'report_paid'}));
      if(row.author===own&&row.status==='payment_reported')
        actions.append(actionButton('Confirm received','/api/home/family-record-action',
          {id:row.id,action:'confirm_paid'}));
    }
    if(row.kind==='handoff'&&row.author!==own&&row.status==='proposed')
      actions.append(actionButton('Acknowledge handoff','/api/home/family-record-action',
        {id:row.id,action:'acknowledge'}),actionButton('Needs review',
        '/api/home/family-record-action',{id:row.id,action:'dispute'},true));
    if(actions.children.length)card.append(actions);
    if(row.kind==='info'&&row.author===own){
      const edit=node('details');edit.append(node('summary','Update information'));
      const form=node('form');
      for(const [name,value] of [['title',row.title],['body',row.body],['link',row.link]]){
        const label=node('label',name==='body'?'Details':name==='link'?'Google document link':'Title');
        const input=name==='body'?node('textarea'):node('input');input.name=name;input.value=value;
        input.maxLength=name==='body'?2000:name==='link'?500:120;label.append(input);form.append(label)}
      const select=node('select');select.name='category';
      for(const category of ['emergency','medical','school','insurance','contacts','other']){
        const option=node('option',category);option.value=category;select.append(option)}
      select.value=row.category;const label=node('label','Type');label.append(select);form.append(label);
      const save=node('button','Save updated version');save.type='submit';form.append(save);
      form.onsubmit=async event=>{event.preventDefault();const values=new FormData(form);
        try{await request('/api/home/family-info-revise','POST',{id:row.id,
          title:values.get('title'),body:values.get('body'),link:values.get('link'),
          category:values.get('category')});await load()}
        catch(error){$('familyRecordStatus').textContent=error.message}};
      edit.append(form);card.append(edit);
    }
    if(row.kind==='handoff'&&row.author===own){
      const edit=node('details');edit.append(node('summary','Update handoff and ask again'));
      const form=node('form');
      for(const [name,value,max,type] of [
        ['title',row.title,120,'text'],['day',row.day,10,'date'],
        ['at_time',row.at_time,5,'time'],['place',row.place,160,'text'],
        ['bring',row.bring,500,'text'],['body',row.body,2000,'textarea']]){
        const label=node('label',name.replaceAll('_',' '));
        const input=type==='textarea'?node('textarea'):node('input');
        input.name=name;input.value=value;input.maxLength=max;
        if(type!=='textarea')input.type=type;
        if(['title','day','place','body'].includes(name))input.required=true;
        label.append(input);form.append(label)}
      const save=node('button','Save revised handoff');save.type='submit';form.append(save);
      form.onsubmit=async event=>{event.preventDefault();
        try{await request('/api/home/family-handoff-revise','POST',
          {id:row.id,...formValues(form)});await load()}
        catch(error){$('familyRecordStatus').textContent=error.message}};
      edit.append(form);card.append(edit);
    }
    if(row.events?.length){const history=node('details');history.append(node('summary','History'));
      for(const entry of row.events)history.append(node('p',
        [names[entry.actor]||entry.actor,entry.action,entry.note,
          new Date(entry.created_at*1000).toLocaleString()].filter(Boolean).join(' · ')));
      card.append(history)}
    if(row.visibility==='shared')card.append(recordReply('/api/home/family-record-action',row.id));
    host.append(card);
  }
  if(!state.data?.family_records?.length)host.append(node('p','No family essentials saved yet.'));
}
function formValues(form){return Object.fromEntries(new FormData(form).entries())}
for(const [id,kind] of [['expenseForm','expense'],['infoForm','info'],
  ['journalForm','journal'],['handoffForm','handoff']]){
  $(id).onsubmit=async event=>{event.preventDefault();const form=event.currentTarget;
    const payload={...formValues(form),kind};
    if(kind==='expense')payload.share_percent=Number(payload.share_percent);
    if(kind==='handoff')payload.visibility='shared';
    try{await request('/api/home/family-record','POST',payload);
      form.reset();$('familyRecordStatus').textContent='Saved with its chosen audience.';await load()}
    catch(error){$('familyRecordStatus').textContent=error.message}
  };
}
function updateScheduleForm(){
  const form=$('scheduleForm'),busy=form.elements.type.value==='busy';
  $('busyFields').hidden=!busy;$('requestFields').hidden=busy;
  for(const input of $('requestFields').querySelectorAll('input,textarea,select'))input.disabled=busy;
  for(const input of $('busyFields').querySelectorAll('input,textarea,select'))input.disabled=!busy;
  form.elements.proposed_plan.required=!busy;
  form.elements.current_plan.required=false;
}
$('rotationForm').elements.weeks.onchange=()=>renderRotationDays();
$('rotationForm').elements.effective_day.onchange=()=>renderRotationDays();
$('rotationSevenSeven').onclick=()=>{
  $('rotationForm').elements.weeks.value='2';renderRotationDays(false);
};
$('rotationTwoTwoThree').onclick=()=>{
  const form=$('rotationForm');form.elements.weeks.value='2';renderRotationDays(false);
  const pattern=['parent_one','parent_one','parent_two','parent_two','parent_one','parent_one','parent_one',
    'parent_two','parent_two','parent_one','parent_one','parent_two','parent_two','parent_two'];
  [...$('rotationDays').querySelectorAll('select')].forEach((select,index)=>select.value=pattern[index]);
};
$('rotationForm').onsubmit=async event=>{
  event.preventDefault();const form=event.currentTarget;
  const payload={effective_day:form.elements.effective_day.value,
    weeks:Number(form.elements.weeks.value),
    overnights:[...$('rotationDays').querySelectorAll('select')].map(select=>select.value)};
  try{await request('/api/home/rotation','POST',payload);
    $('rotationStatus').textContent='Sent for the other parent to review. The agreed rotation stays in place.';
    await load()}
  catch(error){$('rotationStatus').textContent=error.message}
};
$('scheduleForm').elements.type.onchange=updateScheduleForm;updateScheduleForm();
$('scheduleForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget;
  const payload=formValues(form);payload.share_busy=payload.share_busy==='true';
  try{const result=await request('/api/home/schedule','POST',payload);
    form.reset();updateScheduleForm();$('scheduleComposer').open=false;
    $('scheduleStatus').textContent=result.conflicts.length?
      `Saved as a request. Check ${result.conflicts.length} overlapping item(s) below before deciding.`:
      'Saved. The current parenting plan stays in place until both parents agree.';
    await load();openSchedule(result.id)}
  catch(error){$('scheduleStatus').textContent=error.message}
};
load();
