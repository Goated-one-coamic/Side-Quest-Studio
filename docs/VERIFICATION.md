# Implementation and verification

The starting checkout contained only Git metadata. The remote advertised no refs. There were no earlier commands, database files, deployment settings or application behavior to migrate. Development began in the existing checkout. New databases initialize on startup. Existing supported schemas upgrade incrementally with a pre-upgrade snapshot.

| Phase | Delivered functionality and command families | Principal files | Checks and remaining verification |
| --- | --- | --- | --- |
| 1. Foundation | Bot startup, per-guild prefix, command checks, global slash sync, interactive searchable help | `main.py`, `core/storage.py`, `core/ui.py`, `core/access.py`, `cogs/help.py` | Loaded cogs in the real library, serialized registration, reopened SQLite, checked guild isolation. Live sync requires an authorized Discord connection. |
| 2. Moderation and management | Member moderation, bans and warnings, purge filters, channel overwrites, role editing, temporary roles, command restrictions | `cogs/moderation.py`, `cogs/management.py`, `cogs/staff.py`, `core/overwrites.py` | Tested equal-rank denial, purge age and failure reporting, warning persistence and overwrite recovery. Validate transitions with real bot, moderator and member roles in a test guild. |
| 3. Security | Anti-nuke evidence windows and per-action thresholds, trusted accounts, anti-bot, emergency snapshots, word and spam rules | `cogs/security.py`, `cogs/antibot.py`, `cogs/filters.py` | Exercised stale and duplicate audit entries, threshold-triggered timeout, safe word matching and repeated-message enforcement with mocks. Audit feed availability depends on Discord and the bot’s permissions. |
| 4. Tickets | Category and panel setup, private creation, persistent controls, claiming, member controls, lifecycle, transcripts and statistics | `cogs/tickets.py`, `core/storage.py` | Mocked creation and closure, private overwrite policy, duplicate prevention, staff rejection, reopening storage and restoration of panel controls. Validate actual channel visibility and transcript delivery in Discord. |
| 5. Greetings | Separate welcome and goodbye routing, template editing, embed styling, draft preview and delivery switches | `cogs/greetings.py` | Checked placeholder rendering, draft isolation, unknown field rejection and migration of a stored greeting. Real join and leave events require the Members intent. |
| 6. Utilities | Public profile and guild information, directories, AFK, polls, reports, calculator, reminders, embeds and emoji utilities | `cogs/utilities.py`, `core/math.py` | Ran the calculator via prefix and slash dispatch with mocked transport. Checked arithmetic limits and prohibited syntax. Member invoice data is unavailable through the standard API. |
| 7. Additional systems | Self-service panels, auto roles, status roles, attachment rules, automatic reactions and provider polling | `cogs/assignment.py`, `cogs/media.py`, `cogs/notifications.py` | Checked privileged-role rejection, persistent role buttons and YouTube response interpretation. Real Twitch/YouTube delivery requires provider credentials. Presence roles require visible presence data. |
| 8. Dashboard and automation | Sixteen dashboard sections, command execution through the normal dispatcher, command search, per-event logs and configurable announcements | `cogs/administration.py` | Checked menu navigation, administrator access and filtered help for a restricted descendant and a role-restricted command. Interactions were mocked. |
| 9. Deployment and recovery | Worker startup on Linux, Railway configuration, Bot-Hosting.com instructions, SQLite export/import, migrations and command catalog | `Procfile`, `railway.json`, `requirements.txt`, `.env.example`, `core/backup.py`, `core/catalog.py`, `docs/`, `tests/` | Ran the startup hook through a mocked Discord bulk registration response, checked option counts and uniqueness, tested migration, backup and restore. Both hosts still need a live deployment check. |

The registry contains 270 hybrid commands and group callbacks, organized under 73 global application command roots. The full list and supported prefix aliases are in the [command reference](COMMANDS.md). Every explicitly named command in the specification resolves to a registered command or prefix shortcut except `list invoice`, which Discord’s standard bot API cannot supply.

## Reproduce the offline checks

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m unittest discover -v
.venv/bin/python -m compileall -q main.py core cogs tests
.venv/bin/python -m core.catalog
```

Twenty tests passed on the cloud machine with Python 3.12. No live guild or hosting account participated in those tests. Destructive operations, Discord-side hierarchy and channel overrides, gateway reconnects, notification credentials and host storage durability remain live acceptance checks. The deployment guides describe those checks.

