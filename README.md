# Oakridge Management Bot

A Discord management bot built with Python, discord.py and SQLite. The project keeps the existing moderation, staff, sessions, leave, Roblox and ticket systems, and adds staff lifecycle tools plus an interactive configuration panel.

## Systems
- Staff promotions, demotions, infractions, staff history and member records
- Infraction voiding with preserved original records and a void audit trail
- Confirmed staff termination and retirement records
- Interactive `/config` panel with read-only role, channel and permission discovery
- Leave-of-absence requests and reviews
- Session hosting, voting, attendance and history
- Moderation, Roblox linking and support tickets with transcripts

## Setup
1. Use Python 3.10 or newer.
2. Install dependencies: `python3 -m pip install -r requirements.txt`.
3. Set `DISCORD_TOKEN` and `GUILD_ID` in your local `.env` file.
4. Enable the Server Members Intent in the Discord Developer Portal.
5. Run `python3 -m compileall .`, then `python3 main.py`.

Optional branding variables: `BOT_BRAND=Oakridge` and `BOT_FOOTER=OAKRIDGE • MANAGEMENT SYSTEMS`.

## First-time server setup
Run `/config` as an administrator. The scanner suggests likely existing staff roles (including Warning 1–3, Strike 1–3, HR, Senior HR, LOA and Retired) and channels (logs, staff feedback and applications). The panel also checks core bot permissions and shows the bot's highest role.

Discovery is read-only. It does not create, delete, rename, reorder or assign roles or channels. The scanner saves candidate IDs for review; it does not silently replace the project's configured role IDs.

## Staff commands added
- `/voidinfraction`: marks an infraction void, retaining its original row and adding who/when/why metadata.
- `/staffterminate`: opens an explicit confirmation before removing configured staff roles and recording termination.
- `/staffretire`: records a retirement without changing roles automatically.

Existing command names and features remain in the existing cogs.

## Important migration note
The original `config.py` still contains Atlanta Roleplay role/channel IDs and the default guild ID. Before running this on Oakridge, replace those IDs with Oakridge's actual IDs and set the correct `GUILD_ID`. The discovery panel is a review aid, not an automatic ID migration. Back up the SQLite database before deploying. Never commit `.env` or share the bot token.
