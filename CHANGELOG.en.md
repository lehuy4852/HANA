# Changelog

*[Tiếng Việt](CHANGELOG.md) · **English***

Hana version history, newest first. Read it in the app under **Settings → Updates**.

Format: each version is a `## [x.y.z] - date` block, with changes grouped under `### Added / Fixed / Improved / Security`.

## [1.15.0] - 2026-12-24
### Added
- **Assistants tag everyone or chosen people in a Zalo group.** When sending to a group, an assistant can tag everyone (@All) or the people you name, and they are notified as with a tag made by hand. It checks that each person is in the group first; if not, nothing is sent and it tells you. It tags everyone only when you ask.

## [1.14.0] - 2026-12-21
### Added
- **Assistants add and remove Zalo group members.** The Zalo connection can list a group's members (name, owner, deputies, whether this account may remove people), add people by Zalo account or phone number, and remove members. At most 10 people per call so Zalo does not lock the account. It never removes the account itself or the group's owner, and the assistant asks the owner first. Removing members needs the account to be the group's owner or a deputy.
- **Assistants set and delete Zalo group reminders.** Assistants list reminders, create one (with daily, weekly or monthly repeat) and delete one. Times are Vietnam time, even on a server running in UTC.

## [1.13.0] - 2026-12-19
### Added
- **Hair works in the Salon web editor.** The Photos & video tab has a "Hair works" panel showing the pictures of the web's "Made at the salon" section, the built-in ones included. The salon adds, reorders, hides or deletes them, and the web follows on Save.
- **Staff tab.** Each stylist shows the current portrait with a Change photo button, plus name, title and a Show switch.
- **Products tab.** Edit the name, brand, description, price and photo of each "Hair care at home" product, add or remove products and reorder them.
### Fixed
- Photos uploaded to the "Hair works library" position never showed anywhere on the web. They now lead the "Made at the salon" section.

## [1.12.0] - 2026-12-16
### Added
- **Auto-posting from a Google Drive folder.** Each salon Page takes one Drive folder link. Inside it, each post is a subfolder named after its date and time, for example `18-12 19h00`, holding 1-10 photos or 1 video and a `caption` file. Hana scans every 15 minutes (with a Scan now button), shows the posts on the week/month calendar in each Page's colour, and posts them on time. It reads the folder again at posting time, so a last-minute change to a photo or caption still goes out.
- **Videos and Reels.** A vertical video of 3-90 seconds goes up as a Reel, any other video as a regular video.
- **Clear notice of posts that cannot go out, and how to fix them.** A post with no time, no caption, no photo, or both photos and a video shows in yellow with a fix-it line and is not posted. A post whose time had already passed when the link was pasted is not posted on its own. Each post has Open folder on Drive, Post now and Hold buttons.
- **Sections per salon account.** On the Staff page each salon account has a "Sections of /salon" row with quick buttons Posts only, Reception and All. Someone limited to Posts sees only that section, on the phone too, and typing another section's link does not open it. Existing accounts keep every section.

## [1.11.1] - 2026-12-16
### Fixed
- **The salon web booking panel no longer lags between taps.** It used to ask the server one stylist and one day at a time, about 70 requests for "any stylist", and again on every tap. It now asks once when the panel opens, and choosing a service, stylist, day or time shows at once. On Confirm it still asks the server again to make sure the time is free.

## [1.11.0] - 2026-12-16
### Added
- **The first salon customer's web redone in a Korean salon style.** It has a home page, About (the salon's story, 3 values, why choose the salon), a 9-person team with real photos, real prices by hair length with a size chart, Products, Directions and FAQ.
- **A booking page of its own at ngoctranhair.vn/datlich.** Visitors land straight on the booking panel. Closing it lets them browse the rest of the web.
- **Last start time.** The salon closes at 19:30 but still takes customers who start by 18:00, even for long services that run past closing. After 18:00, only services that end by 19:30 are offered.
### Improved
- **Salon data moves to the new web once.** That covers 9 stylists, 5 priced services, the hotline and the 19:30 closing time. Real shifts, hidden stylists, uploaded photos and services the salon added itself are kept. Only the old sample days off (one per stylist) are dropped, and the salon enters the real ones in Web salon.

## [1.10.0] - 2026-12-08
### Added
- New "Customer care" group in the salon sidebar with 5 pages: Zalo of the salon, Customers, Care schedule, Promo messages, Care results.
- "Zalo of the salon": 3 status cards (nick, assistant, alert group) plus quick switches. The salon can switch its assistant to "answer every private chat", and turn on friend auto-accept, complaint alerts and customer-data reading itself.
- The Zalo assistant can read the salon's customer data. Each customer gets a private profile (visits, services, stylist, birthday, next booking) that is read only in the chat with that customer. Staff notes are not included.
- New care message "Ask about the hair after a visit" (3 days by default), with separate texts for perm, colour and other services.
- "Auto-send" in the care schedule. The salon's Zalo assistant sends the day's care messages at the salon's time slots (default 09:30, 15:00, 19:30), up to a set number per slot, 40-90 s apart. Numbers with no Zalo account stay on the manual list. Off by default.
- "Care results": messages sent (by hand or automatically), by kind, which customers booked again afterwards, and which ones the assistant could not send.
- Post page redesigned:
- The salon connects its own Google Drive with its own Gmail and picks post photos straight from Drive. Hana reads only the photos the salon picks, uploads nothing to Drive and keeps nothing. Hana's owner sets up the Google app once.

## [1.9.0] - 2026-12-07
### Added
- The salon account picks its own Zalo group for complaint alerts: choose the salon's Zalo nick, Hana lists that nick's groups to click, then Save and send a test. A group id can still be typed by hand.
- Hana's owner ticks which Zalo nicks belong to the salon; the salon only sees and uses those.
- The salon inbox gains an "All" button that merges every Page and Zalo chat, next to the per-channel buttons.
- Each chat shows a Facebook or Zalo icon so the salon sees where the message came from.

## [1.8.1] - 2026-12-06
### Fixed
- When a customer complained on the Page and the assistant sent the salon's apology (or wait line) itself instead of handing over, no alert was raised. Hana now recognises that line and still shows the red alert on the Overview, takes the assistant out of the chat and tells the Zalo group once plugged in.

## [1.8.0] - 2026-12-05
### Added
- A salon's Page assistant recognises complaints (bad result, rude staff, asking for a redo or refund, threatening a bad review) and messages that need a person. The assistant does not handle them itself: Hana sends the customer a holding line the salon can edit, takes the assistant out of that chat and shows a red alert on the salon's Overview, at most one alert per customer per 30 minutes.
- A slot in the salon's Settings for the Zalo group that receives the alerts (only Hana's owner plugs it in). Once plugged in, Hana posts each alert to the group from the salon's Zalo nick with a fixed template; the Page assistant itself still cannot send anything outside the chat.

## [1.7.0] - 2026-12-05
### Added
- Salon account Customers page: import the salon's own customer list from an Excel file (.xlsx), a CSV, or rows pasted from Excel/Google Sheets. Columns: name, phone, date of birth, last visit. Columns are guessed, a preview shows bad rows, phone numbers that lost their leading 0 in Excel are mended, and a known phone merges into the existing customer.
- Imported customers feed automatic customer care: birthday wishes on the day and invitations back after the set number of days since the last visit.

## [1.6.1] - 2026-12-05
### Fixed
- Salon account Posts page: the "Post now / Schedule" choice no longer covers its label.

## [1.6.0] - 2026-12-05
### Added
- Salon account Customers page: customers grouped from bookings by phone, with visits, last visit, usual service and stylist, estimated spend; notes, birthday and labels per customer.
- Automatic customer care: a daily to-do of customers to message (tomorrow's reminder, thanks for yesterday, re-book a no-show, invite back, birthday) with ready messages, sent in one tap via Zalo or SMS. Templates are editable.
- Zalo send lists for a customer group, with each name filled in and who was sent remembered.
- Posts to the salon's Facebook Page (text and up to 10 photos), now or scheduled. Hana's owner picks which Page a salon may post to.
- Report: bookings, arrivals, no-shows, estimated revenue from the price list, new and returning customers, by stylist, service, source, day and hour.

## [1.5.1] - 2026-12-04
### Security
- Escape stylist names, services and other text on the salon web to block script injection.
- Zalo and Fanpage links must use https://.
- Uploads are checked by real file type with stricter size limits.
- Salon accounts can no longer enable Google indexing or change the owner's opening hours.
### Fixed
- Two devices editing the salon web no longer overwrite each other.
- Stylist picker for one-off leave keeps its selection.
- Deleted stylist portraits no longer come back.
- Weekly days off now show on the customer booking calendar.
- "Today's stylists" board counts finished bookings correctly; better default busy-until time.
- Logout shown on phones; call button hidden when there is no hotline.

## [1.5.0] - 2026-12-04
### Added
- **Custom shift hours.** Tap a shift cell to pick All day, Morning, Afternoon, Off or Custom hours (e.g. 10:00-18:00) with an optional break. The web only offers times inside them.
- **Busy from-to.** One-off absences can now cover a time range (e.g. busy 10:00-12:00 on Thursday): the web blocks that stretch and keeps the rest of the day bookable.
- **Stylists today.** Overview and Bookings show who is free, with a client, or busy until when. Reception taps a stylist for Busy 30 min, Busy 1 hour, Busy until, Off today or Free again: the web blocks it at once and reopens on its own. Clients already booked into that time are listed to call.
- The booking grid shades a stylist's busy stretches.

## [1.4.0] - 2026-12-04
### Added
- **Salon accounts.** In staff permissions, tie a staff account to a salon: that person signs in at `/salon` and sees only their own salon (no owner pages, no other salons).
- **Salon overview:** today's bookings, upcoming clients, web bookings nobody has confirmed yet, and where bookings came from over 7 days.
- **Bookings** inside the salon account in Hana's colours; out-of-shift cells and stylists' days off are shaded.
- **Page + Zalo inbox:** the salon's conversations in one place, manual replies, and "hand to a person" / "back to the assistant".
- **Salon website editing, live on save:** upload photos/videos (photos are shrunk automatically), pick cover, about and gallery images; opening hours per day; each stylist's shift (morning/afternoon/off); one-off days off; service prices; hotline, Zalo, Facebook and a promo line. A phone preview shows the result. After a shift change Hana lists booked clients who now fall outside working hours so the salon can call them.
- **Settings:** booking-alert voice and domain.
- Staff with a salon account who open Hana's home page are sent to their salon page.

## [1.3.1] - 2026-12-04
### Fixed
- **Scheduled jobs always run on the brain that made them.** A job that fired while the dashboard had another brain open used that brain instead: it reported a file "outside the working brain" and lost the original brain's Zalo tools. Every reminder, background task and goal now carries its own brain (files, tools, Zalo connection) whatever brain is on screen.

## [1.3.0] - 2026-12-04
### Added
- **Salon booking book (the /lich-hen page).** Bookings laid out per stylist, per day. Reception adds phone and walk-in bookings, marks Arrived / Done / No-show / Cancelled, moves a time or a stylist. Hana refuses to double-book a stylist.
- **The salon's booking web runs on Hana.** It lives at /w/<salon>/ and on the salon's own domain (ngoctranhair.vn). Free times come straight from the booking book: a web booking lands in Hana at once, and a booking reception writes in Hana shows as taken on the web. The salon domain opens the salon web only, never the admin pages. A draft web stays hidden from search engines until the salon turns "cho_google" on.
- **Spoken alerts for new bookings.** A web booking makes the reception computer chime and read out the customer, service, time and stylist, repeating every 2 minutes until someone presses "Heard". The Hana bell and phone push notify at the same time.

## [1.2.0] - 2026-12-02
### Added
- **All eight staff tabs work.** Inbox (see what customers wrote and how the AI answered, reply instead of the AI, hand back to the AI, "fix this answer and teach"), Groups (the "who the bot answers" part of the bot form), Scheduled messages (weekly or once, send now, skip once, sent log; exact text, at most 10 chats per schedule), Temporary notices with an end date (taken off the assistant when they expire), Training chat (the AI only proposes, nothing is saved until Apply) and the team's change history for team leads. Each tab follows the permissions the owner ticked.

## [1.1.1] - 2026-12-02
### Improved
- **Staff page uses the new layout.** Left column with the team's assistants (on or off) and teammates; a wide panel with tabs Inbox, Training chat, Groups, Instructions, Documents, Scheduled messages, Try, History. Tabs without permission are hidden, unfinished ones say "coming soon". A pasted chat preamble at the top of the instructions gets a warning.

## [1.1.0] - 2026-12-02
### Added
- **Staff permissions.** Advanced > Staff permissions: create teams per brain, hand bots to a team, add staff (lead or member) and tick each person's permissions. Staff sign in at `/staff`, see only their team's bots and can do only what the owner ticked. Every other page is blocked. Locking, a new password, a team change or deleting signs them out at once.
- **Usage shows money per day.** Three new cards at the top: spent so far (money and tokens), average per day, month-end pace against the plan price.
- **Usage per assistant.** New table: tokens, API-price money, money per day, share and share of the monthly plan for each assistant. A chatbot counts toward the assistant that is its brain.

## [1.0.1] - 2026-12-01
### Added
- **Sign in with Claude account.** A plain sign-in, so Hana sees and uses the connectors added on claude.ai (Facebook Ads, Google Drive, Pancake...).
### Fixed
- **The sidebar shows every item.** The Advanced group is no longer cut off after Terminal.

## [1.0.0] - 2026-12-01
### Added
- **A home page of ready-made tasks.** Hana opens on a box to type what you need and cards for common jobs: orders report, write a post, check ad results, watch a competitor page, summarize a video, reply to customers.
- **A sidebar of five items.** Home, Chat, AI team, Tasks, Connections. Everything else sits under Advanced.
