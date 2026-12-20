# Together feature roadmap

This is a functional comparison, not a copy of another app. [OurFamilyWizard's feature overview](https://www.ourfamilywizard.com/product-features) covers calendar change requests, documented communication, calls, expenses, journal, and an information bank. Its [current plan list](https://support.ourfamilywizard.com/hc/en-us/articles/44249904510221-What-are-the-available-subscription-plans) also describes exports, writing feedback, event import, and optional call recording. Together should solve the same family problems with its own design and clear data ownership.

| Family need | Together local pilot | Next useful step |
| --- | --- | --- |
| Shared schedule and changes | Month grid, parent-approved one- or two-week overnight rotation, dated plans, attributed answers, busy blocks, work/illness/vacation/urgent requests, overlap warnings | Add holiday and school-closure exceptions, exchange times, and a clear return to the regular rotation after agreed changes |
| Event planning | Event proposals, time/place, Google Meet link, reviewable Google Calendar draft | Import school flyers and email as drafts with source; assign transport and childcare; support recurrence, reminders and versioned edits |
| Work availability | Parent-entered private or time-only busy blocks | Let each parent choose Google calendars for [FreeBusy](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query); show conflicts without titles or employer details |
| Vacations and emergencies | Vacation and urgent requests with response state | Show the family's own notice rule, travel details they choose to share, response deadline, and separate urgent contact method; silence never changes the agreed plan |
| Messages and child contact | Parent notes, child posts, approval before a parent-to-child note is delivered | A full parent conversation with attachments, clear delivery/read state, opt-in writing feedback, and separately scoped child/group conversations |
| Calls | Meet links can be placed in plans | Consent-controlled calling and call history; assess recording only with explicit consent and applicable rules |
| Expenses | Amount, split, acknowledgement, reported/confirmed payment, history, Drive receipt link | Attach actual receipts, calculate balances, support reimbursement reconciliation; do not represent a reported payment as bank verification |
| Family information | Private/shared records with categories and revisions, optional Drive/Docs link | Structured medical, school, insurance and emergency-contact fields with a named owner and document access checks |
| Journal and exchanges | Private/shared notes and handoffs with acknowledgement | Selected photos and exchange check-in; if location is offered, capture it only by explicit action and never imply independent proof from a manual entry |
| Records and access | Parent-scoped JSON and printable snapshot | Complete append-only event history, explicit export range, offline backup/restore, later professional access chosen by each parent; do not claim certified records |
| Household tasks | Shared task proposals and completion | Personal Google Tasks follow-ups after an agreed plan, without exposing a parent's private task list |

## Integration order

1. **Schedule truth:** The pilot now has a parent-approved repeating overnight baseline. Add holiday/vacation exceptions, exchange details, and conflict cards tied to the exact affected time. Requests keep the regular baseline visible until a reviewed exception is represented explicitly. [AFCC's parenting plan guidance](https://www.afccnet.org/Resource-Center/Family-Resources/Making-your-Parenting-Plan-Work) emphasizes practical exchange and change details.
2. **Google busy windows:** Separate OAuth consent for each parent and chosen calendars, using Google's [FreeBusy API](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query). The other parent sees only a busy window when that is what its owner chose to share.
3. **Google Calendar mirror:** Each parent chooses which agreed Together events to copy to their own calendar. Store Google event IDs and versions, read back writes, and handle simultaneous edits using [incremental sync](https://developers.google.com/workspace/calendar/api/guides/sync). The current browser only opens a [draft event](https://developers.google.com/workspace/calendar/api/guides/create-events) for manual review.
4. **Documents:** Use Google Picker and the narrow [`drive.file` scope](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) for selected files. A pasted Drive link does not grant the other parent access.
5. **Follow-through:** Offer optional personal Google Tasks for packing, forms, payment or transport follow-up. Together keeps the shared request and decision record.

## Release gate

Before remote use, verify both parent accounts and child views on separate devices, consent and disconnect for each Google account, private/shared filtering, HTTPS, backups and restore, stop control, and a reliable path for urgent contact. A local app entry alone does not prove receipt or agreement.
