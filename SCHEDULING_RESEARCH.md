# Scheduling across two homes

## What parents need to solve

Work shifts, school closures, activities, illness, vacations, and emergencies can collide with the regular parenting schedule. A schedule change needs a clear description of the current arrangement, proposed replacement, transport, reply, and where the usual rotation resumes. Silence is not agreement. Emergency contact needs a separate route because an app entry can be missed.

The [AFCC guide to making a parenting plan work](https://www.afccnet.org/Resource-Center/Family-Resources/Making-your-Parenting-Plan-Work) and [joint custody guide](https://www.afccnet.org/Resource-Center/Family-Resources/A-Guide-for-Joint-Custody-and-Shared-Parenting) emphasize practical details of times, exchanges, school, work, holidays, and mutual changes. [AAP guidance](https://www.healthychildren.org/English/family-life/work-and-child-care/Pages/managing-school-holidays-and-vacations.aspx) notes that school breaks often collide with work schedules. The family's own agreement controls its notice and reply rules; Together must not invent deadlines.

## Pilot workflow now

- A parent can propose a one- or two-week overnight pattern starting on a Monday. The other parent must agree before it appears on the calendar or a child's view. Later approved patterns take effect on their stated Monday; earlier patterns remain in the record. A schedule change can copy the affected agreed overnights into its current-arrangement field.
- A parent can enter a private busy block or share only its date and time. The other parent cannot see the private note or employer. Requests list overlapping shared busy blocks and agreed Together events.
- Change, vacation, and urgent requests include the current and proposed arrangement, affected child, dates, exchange place, driver, contact, and a parent-entered reply date. The other parent can agree or decline with an attributed response. An urgent request can be acknowledged separately from agreement. Unanswered requests stay pending.
- Agreed requests show on the Together calendar as agreed requests. The regular overnight rotation is not silently rewritten by a one-off request, so an agreed exception still needs explicit placement in the schedule. Each parent can open a prefilled Google Calendar draft and review it before saving to their own account.
- Exchange handoffs carry time, place, transport details, belongings or medication, and an acknowledgement. Children do not see adult requests or disputes.

## Google integration to complete

Google's [FreeBusy API](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query) can provide a parent's chosen calendars as busy windows without event titles. This requires a **separate OAuth connection for each parent** and a narrow freebusy scope; the existing Home Google grant is not a two-parent Together connection. A busy window is only shared after its owner chooses to share it. Once a request is agreed, each parent should opt in to mirroring it to their own calendar, with event ID/ETag mapping, readback, and conflict handling per Google's [sync guidance](https://developers.google.com/workspace/calendar/api/guides/sync). This is not active in the local pilot.

Google Tasks may hold a parent's personal packing or follow-up checklist after agreement. The shared request and answer remain in Together. A pasted Google Drive or Docs link is available for selected documents; it does not grant the other parent access. The owner checks Google sharing before posting it.

## Release checks

Before remote use, test both parents' accounts, the real calendar projection, child views, host isolation, HTTPS, backups, and the service stop control. Urgent requests need a reliable contact path outside Together. No app entry alone proves receipt, consent, or safety.
