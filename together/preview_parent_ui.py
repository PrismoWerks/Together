"""Offscreen browser check for Together's parent calendar and child preview."""

import json
import os
from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2


root = Path(__file__).resolve().parent
day = datetime.now().astimezone().date().isoformat()
fixture = {
    "user": {"username": "parent_one", "display_name": "Alex"},
    "parent_names": {"parent_one": "Alex", "parent_two": "Morgan"},
    "csrf": "test-token", "source_available": True,
    "calendar": [
        {"date": day, "title": "School day", "source": "Kids calendar", "child": ""},
        {"id": 1, "date": day, "title": "Tacos", "source": "Together", "kind": "meal", "child": "",
         "status": "proposed", "detail": "Dinner idea", "start_time": "18:00",
         "location": "Home"},
        {"id": 2, "date": day, "title": "Call", "source": "Together", "child": "",
         "status": "agreed", "location": "https://meet.google.com/abc-defg-hij"},
        {"date": day, "title": "Regular overnight · Parent One", "source": "Together rotation",
         "child": "", "status": "agreed", "owner": "parent_one"},
    ],
    "plans": [{"id": 1, "author": "parent_one", "kind": "meal", "title": "Tacos",
               "detail": "Dinner idea", "day": day, "status": "proposed",
               "start_time": "18:00", "location": "Home", "replies": []},
              {"id": 2, "author": "parent_two", "kind": "event", "title": "Call",
               "day": day, "status": "agreed",
               "location": "https://meet.google.com/abc-defg-hij", "replies": []}],
    "meals": {"available": True, "kids_slots": [{"date": day, "child": "Child One",
                "meals": ["school lunch"]}],
              "recipes": [{"title": "Saved recipe", "servings": 4}]},
    "posts": [],
    "rotations": [],
}
html = (root / "home.html").read_text()
html = html.replace('<link rel="stylesheet" href="/home.css">',
                    "<style>" + (root / "home.css").read_text() + "</style>")
html = html.replace('<script src="/parent_session.js" defer></script>',
                    "<script>" + (root / "parent_session.js").read_text() + "</script>")
html = html.replace('<script src="/home.js" defer></script>', "")
stub = ("window.fetch=async()=>({ok:true,status:200,json:async()=> (" +
        json.dumps(fixture) + ")});")
html = html.replace("</body>", "<script>" + stub + "</script><script>" +
                    (root / "home.js").read_text() + "</script></body>")
html = html.replace("</body>", """<script>setTimeout(()=>{
  const login=document.getElementById('loginForm');
  login.elements.username.value='Alex';
  login.elements.password.value='a fictional long password';
  login.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
  const setup=document.getElementById('setupForm');
  setup.elements.display_name.value='Taylor';
  setup.elements.password.value='a fictional long password';
  setup.elements.again.value='a fictional long password';
  setup.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
},150)</script></body>""")
preview_view = os.getenv("TOGETHER_PREVIEW_VIEW", "")
if preview_view in {"meals", "messages", "scheduling", "essentials", "more"}:
    html = html.replace("</body>",
        f"<script>setTimeout(()=>showView('{preview_view}',false),220)</script></body>")
if os.getenv("TOGETHER_PREVIEW_ROTATION") == "1":
    html = html.replace("</body>",
        "<script>setTimeout(()=>{document.getElementById('rotationComposer').open=true},260)</script></body>")
preview_mode = os.getenv("TOGETHER_PREVIEW_MODE", "")
if preview_mode in {"schedule", "day", "week", "month"}:
    html = html.replace("</body>",
        f"<script>setTimeout(()=>{{state.mode='{preview_mode}';drawCalendar()}},260)</script></body>")

view = WebKit2.WebView()
window = Gtk.OffscreenWindow()
window.set_default_size(int(os.getenv("TOGETHER_UI_WIDTH", "1100")), 850)
window.add(view)
window.show_all()
passed = []


def check():
    script = """(()=>{
      const $=id=>document.getElementById(id);
      showView('calendar',false);
      const ready=!$('app').hidden && $('mealPlan').textContent.includes('Tacos') &&
        $('mealPlan').textContent.includes('18:00') &&
        $('mealForm').textContent.includes('Only me') &&
        $('meals').textContent.includes('Saved recipe') &&
        $('days').children.length===42 &&
        $('mealWeekGrid').querySelectorAll('.mealDay').length===7 &&
        $('mealWeekGrid').textContent.includes('Child One · school lunch') &&
        !!$('supperlistActions').querySelector('a[href="http://127.0.0.1:8766/login.html"]') &&
        !$('supperlistActions').querySelector('a[href*="#recipes"]') &&
        $('accountSection').textContent.includes('backup code') &&
        $('recoverPanel').textContent.includes('Forgot password?') &&
        $('purposeSection').textContent.includes('What stays private') &&
        $('archiveSection').textContent.includes('Download JSON') &&
        $('archiveSection').querySelector('a[href="/api/home/export"]') &&
        $('archiveSection').querySelector('a[href="/api/home/report"]') &&
        $('parentNoteForm').textContent.includes('Call recap (no recording)') &&
        $('planForm').textContent.includes('Google Meet call') &&
        !!$('plans').querySelector('a[href="https://meet.google.com/abc-defg-hij"]') &&
        !!$('plans').querySelector('a[href^="https://calendar.google.com/calendar/render"]') &&
        !meetLink('https://meet.google.com.evil.test/abc-defg-hij') &&
        !meetLink('https://meet.google.com:444/abc-defg-hij') &&
        !$('adultNav').hidden;
      const startsClear=!$('calendar').hidden && !$('plansSection').hidden &&
        $('mealsSection').hidden && $('postsSection').hidden && $('archiveSection').hidden &&
        $('planComposer').hidden && $('mealComposer').hidden;
      const authReset=!$('loginForm').elements.username.value &&
        !$('setupForm').elements.display_name.value &&
        $('signInName').textContent.includes('Alex');
      $('calendarAddPlan').click();
      const addPlan=!$('planComposer').hidden && $('planForm').elements.day.value===today();
      $('cancelPlan').click();
      $('adultNav').querySelector('[data-view="meals"]').click();
      const mealsTab=!$('mealsSection').hidden && $('calendar').hidden;
      $('addMeal').click();
      const addMeal=!$('mealComposer').hidden && $('mealForm').elements.day.value===today();
      $('cancelMeal').click();
      $('adultNav').querySelector('[data-view="messages"]').click();
      const messagesTab=!$('postsSection').hidden && !$('notesSection').hidden && $('mealsSection').hidden;
      $('writeParent').click();const writeNote=!$('parentComposer').hidden;
      $('cancelParentNote').click();
      $('adultNav').querySelector('[data-view="scheduling"]').click();
      const schedulingTab=!$('schedulingSection').hidden &&
        $('scheduleForm').textContent.includes('Vacation request') &&
        $('scheduleForm').textContent.includes('busy time');
      $('rotationComposer').open=true;
      const noHorizontalOverflow=document.documentElement.scrollWidth<=window.innerWidth+2;
      const rotationEditor=$('rotationDays').querySelectorAll('select').length===14 &&
        $('rotationDays').textContent.includes('Alex') &&
        $('rotationForm').elements.effective_day.value;
      $('rotationTwoTwoThree').click();
      const rotationTemplate=[...$('rotationDays').querySelectorAll('select')].map(select=>select.value);
      const twoTwoThree=rotationTemplate[0]==='parent_one'&&rotationTemplate[2]==='parent_two'&&
        rotationTemplate[7]==='parent_two'&&rotationTemplate[9]==='parent_one';
      state.data.rotations=[{id:7,author:'parent_two',effective_day:'2027-01-11',weeks:1,
        overnights:Array(7).fill('parent_two'),status:'proposed',events:[]}];
      drawRotations();
      const rotationApproval=$('rotationList').textContent.includes('Agree to rotation') &&
        $('rotationComposer').hidden;
      state.data.rotations=[];drawRotations();
      $('adultNav').querySelector('[data-view="essentials"]').click();
      const essentialsTab=!$('familyRecordsSection').hidden &&
        $('expenseForm').textContent.includes('Cost in dollars') &&
        $('handoffForm').textContent.includes('Belongings or medication');
      $('adultNav').querySelector('[data-view="more"]').click();
      const moreTab=!$('archiveSection').hidden && !$('accountSection').hidden && $('calendar').hidden;
      $('adultNav').querySelector('[data-view="calendar"]').click();
      const mobileGlance=window.innerWidth>750 ||
        (getComputedStyle($('calendarBody')).display==='flex' &&
         getComputedStyle($('agenda')).order==='1');
      $('month').click();
      const month=$('days').children.length===42 && $('days').querySelector('.eventChip');
      $('week').click();const week=$('days').children.length===7 &&
        $('days').classList.contains('weekList') && $('days').textContent.includes('Tacos');
      $('schedule').click();const schedule=!$('scheduleList').hidden &&
        $('scheduleList').textContent.includes('School day') &&
        $('scheduleList').querySelector('.scheduleTimeline .scheduleEvent') &&
        !$('scheduleSpan').hidden;
      $('scheduleSpan').value='1';$('scheduleSpan').dispatchEvent(new Event('change'));
      const oneDay=$('scheduleList').querySelectorAll('.scheduleColumn').length===1;
      $('dayView').click();const dayView=$('days').hidden &&
        !$('agenda').hidden && $('agenda').textContent.includes('School day');
      $('jumpDate').value=today();$('jumpDate').dispatchEvent(new Event('change'));
      const jumpDate=state.day===today() &&
        $('calendarTitle').textContent.includes(label(today(),{month:'long'}));
      $('month').click();
      $('filterMeals').checked=false;$('filterMeals').dispatchEvent(new Event('change'));
      const filtered=!$('days').textContent.includes('Tacos');
      $('filterMeals').checked=true;$('filterMeals').dispatchEvent(new Event('change'));
      $('mealWeekGrid').querySelector('.mealDay button').click();
      const slotPicked=$('mealForm').elements.meal_slot.value==='dinner' &&
        $('mealForm').elements.day.value===state.mealWeek;
      $('meals').querySelector('button').click();
      const recipePicked=$('mealForm').elements.title.value==='Saved recipe' &&
        $('mealForm').elements.meal_visibility.value==='private';
      const owner=state.data.user.username,ownerMeals=state.data.meals;
      state.data.user.username='parent_two';drawMeals();
      const noOtherPlanner=!!$('supperlistActions').querySelector('.supperlistConnect') &&
        !$('storePreferences').hidden &&
        !$('mealWeekGrid').textContent.includes('Child One · school lunch') &&
        !$('meals').textContent.includes('Saved recipe');
      state.data.user.username=owner;state.data.meals=ownerMeals;drawMeals();
      state.supperlist={connected:false,hosted_elsewhere:true};drawMeals();
      const privateHostGuard=$('mealForm').elements.meal_visibility.querySelector('option[value="private"]').disabled &&
        !$('supperlistActions').querySelector('.supperlistConnect') &&
        $('supperlistSummary').textContent.includes('Private meals stay with you');
      state.supperlist=null;drawMeals();
      state.day=today();drawCalendar();
      [...$('agenda').querySelectorAll('button')].find(button=>button.textContent==='Open plan').click();
      const opensPlan=document.activeElement?.id==='together-plan-1';
      state.data.plans.push({id:99,author:'parent_two',kind:'meal',title:'Dinner idea',
        day:today(),meal_slot:'dinner',meal_for:'family',meal_visibility:'shared',
        status:'proposed',replies:[]});
      draw();
      const needsAnswer=$('adultNav').querySelector('[data-view="meals"]').textContent.includes('1') &&
        $('mealNeedsAnswer').textContent.includes('need your answer');
      state.data.plans.pop();draw();
      const tabs=$('profiles').querySelectorAll('button');
      if(tabs.length<2)return JSON.stringify({ready,month,tabs:tabs.length,
        error:$('error').textContent,appHidden:$('app').hidden,
        fetch:String(window.fetch).slice(0,100),scripts:document.scripts.length});
      tabs[1].click();
      const child=$('adult').hidden && $('adultNav').hidden && $('days').children.length===7 &&
        !$('agenda').textContent.includes('Tacos') &&
        !$('agenda').textContent.includes('Call') &&
        $('agenda').textContent.includes('School day');
      return JSON.stringify({ready,startsClear,authReset,addPlan,mealsTab,addMeal,messagesTab,writeNote,schedulingTab,rotationEditor:!!rotationEditor,twoTwoThree,rotationApproval,noHorizontalOverflow,essentialsTab,moreTab,mobileGlance,month:!!month,week,schedule:!!schedule,oneDay,dayView,jumpDate,filtered,slotPicked,recipePicked,noOtherPlanner,privateHostGuard,opensPlan,needsAnswer,child,error:$('error').textContent});
    })()"""

    def done(web, result, *_):
        try:
            passed.append(json.loads(web.evaluate_javascript_finish(result).to_string()))
        except GLib.Error as exc:
            print(exc)
            passed.append(False)
        Gtk.main_quit()

    view.evaluate_javascript(script, -1, None, None, None, done)
    return False


def loaded(_view, event):
    if event == WebKit2.LoadEvent.FINISHED:
        if os.getenv("TOGETHER_PREVIEW_PATH"):
            GLib.timeout_add(400, capture)
        GLib.timeout_add(450, check)


def capture():
    picture = window.get_pixbuf()
    if picture:
        picture.savev(os.environ["TOGETHER_PREVIEW_PATH"], "png", [], [])
    return False


view.connect("load-changed", loaded)
view.load_html(html, "https://local.test/")
GLib.timeout_add_seconds(10, Gtk.main_quit)
Gtk.main()
assert passed == [{"ready": True, "startsClear": True, "authReset": True, "addPlan": True,
                   "mealsTab": True, "addMeal": True, "messagesTab": True,
                   "writeNote": True, "schedulingTab": True, "rotationEditor": True,
                   "twoTwoThree": True, "rotationApproval": True,
                   "noHorizontalOverflow": True, "essentialsTab": True,
                   "moreTab": True, "mobileGlance": True,
                   "month": True, "week": True, "schedule": True,
                   "oneDay": True, "dayView": True, "jumpDate": True,
                   "filtered": True, "slotPicked": True, "recipePicked": True,
                   "noOtherPlanner": True, "privateHostGuard": True,
                   "opensPlan": True, "needsAnswer": True,
                   "child": True, "error": ""}], passed
print("Together parent browser UI passed")
