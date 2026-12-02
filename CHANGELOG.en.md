# Changelog

*[Tiếng Việt](CHANGELOG.md) · **English***

Hana version history, newest first. Read it in the app under **Settings → Updates**.

Format: each version is a `## [x.y.z] - date` block, with changes grouped under `### Added / Fixed / Improved / Security`.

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
