import json
import re
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import DATABASE_PATH
from embeds import make_embed, section, success_embed, error_embed

CHANNEL_KEYS = {"logs", "infraction_logs", "promotion_logs", "feedback", "applications"}
PATTERNS = {
    "staff": [r"^staff$", r"staff member", r"team member"],
    "warning_1": [r"warning\s*1", r"warn\s*1", r"1st warning"],
    "warning_2": [r"warning\s*2", r"warn\s*2", r"2nd warning"],
    "warning_3": [r"warning\s*3", r"warn\s*3", r"3rd warning"],
    "strike_1": [r"strike\s*1", r"1st strike"],
    "strike_2": [r"strike\s*2", r"2nd strike"],
    "strike_3": [r"strike\s*3", r"3rd strike"],
    "loa": [r"leave of absence", r"\bloa\b", r"on leave"],
    "retired": [r"retired", r"retirement"],
    "hr": [r"human resources", r"\bhr\b"],
    "shr": [r"senior hr", r"senior human resources", r"\bshr\b"],
    "management": [r"management", r"executive"],
    "logs": [r"bot[-_ ]?logs", r"staff[-_ ]?logs", r"management[-_ ]?logs", r"audit[-_ ]?logs"],
    "infraction_logs": [r"infraction[-_ ]?logs", r"discipline[-_ ]?logs"],
    "promotion_logs": [r"promotion[-_ ]?logs", r"staff[-_ ]?changes"],
    "feedback": [r"staff[-_ ]?feedback", r"feedback"],
    "applications": [r"applications", r"staff[-_ ]?apps"],
}

async def set_setting(guild_id, key, value):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            """INSERT INTO guild_settings (guild_id, setting_key, setting_value)
               VALUES (?, ?, ?)
               ON CONFLICT(guild_id, setting_key)
               DO UPDATE SET setting_value = excluded.setting_value""",
            (guild_id, key, str(value)),
        )
        await db.commit()

async def get_setting(guild_id, key):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        cursor = await db.execute(
            "SELECT setting_value FROM guild_settings WHERE guild_id = ? AND setting_key = ?",
            (guild_id, key),
        )
        row = await cursor.fetchone()
        return row[0] if row else None

class ConfigSelect(discord.ui.Select):
    def __init__(self, cog):
        self.cog = cog
        options = [
            discord.SelectOption(label="Overview", value="overview", description="System status and setup summary", emoji="📊"),
            discord.SelectOption(label="Role discovery", value="roles", description="Detected staff and discipline roles", emoji="🛡️"),
            discord.SelectOption(label="Channel discovery", value="channels", description="Detected logs and workflow channels", emoji="🗂️"),
            discord.SelectOption(label="Permissions", value="permissions", description="Bot permissions and role hierarchy", emoji="🔐"),
        ]
        super().__init__(placeholder="Choose a configuration section…", min_values=1, max_values=1, options=options)

    async def callback(self, interaction):
        await self.cog.render(interaction, self.values[0])

class ConfigView(discord.ui.View):
    def __init__(self, cog, owner_id):
        super().__init__(timeout=180)
        self.owner_id = owner_id
        self.add_item(ConfigSelect(cog))

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This configuration panel belongs to another administrator.", ephemeral=True)
            return False
        if not (interaction.user.guild_permissions.administrator or interaction.user.guild_permissions.manage_guild):
            await interaction.response.send_message("Manage Server or Administrator permission is required.", ephemeral=True)
            return False
        return True

class Configuration(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def is_admin(self, member):
        return member.guild_permissions.administrator or member.guild_permissions.manage_guild

    async def scan(self, guild):
        role_matches, channel_matches = {}, {}
        for key, patterns in PATTERNS.items():
            is_channel = key in CHANNEL_KEYS
            items = guild.text_channels if is_channel else guild.roles
            matches = [
                {"id": item.id, "name": item.name}
                for item in items
                if any(re.search(pattern, re.sub(r"[_-]+", " ", item.name.lower())) for pattern in patterns)
            ]
            if matches:
                (channel_matches if is_channel else role_matches)[key] = matches
        await set_setting(guild.id, "discovery_roles", json.dumps(role_matches))
        await set_setting(guild.id, "discovery_channels", json.dumps(channel_matches))
        await set_setting(guild.id, "last_scan", discord.utils.utcnow().isoformat())
        return role_matches, channel_matches

    async def render(self, interaction, page):
        guild = interaction.guild
        roles = json.loads(await get_setting(guild.id, "discovery_roles") or "{}")
        channels = json.loads(await get_setting(guild.id, "discovery_channels") or "{}")
        if page == "roles":
            embed = make_embed("OAKRIDGE | ROLE DISCOVERY", "Existing roles that appear to match management functions. Matches are suggestions and are not automatically modified.", status="info")
            labels = {
                "staff":"Staff", "warning_1":"Warning 1", "warning_2":"Warning 2", "warning_3":"Warning 3",
                "strike_1":"Strike 1", "strike_2":"Strike 2", "strike_3":"Strike 3",
                "loa":"Leave of Absence", "retired":"Retired", "hr":"HR", "shr":"Senior HR", "management":"Management",
            }
            for key, label in labels.items():
                found = roles.get(key, [])
                value = "\n".join(f"<@&{item['id']}> ({item['id']})" for item in found) if found else "No matching role detected."
                section(embed, label, value, inline=True)
        elif page == "channels":
            embed = make_embed("OAKRIDGE | CHANNEL DISCOVERY", "Detected channels for audit trails and staff workflows. No channels have been created or modified.", status="info")
            labels = {"logs":"General Logs", "infraction_logs":"Infraction Logs", "promotion_logs":"Promotion Logs", "feedback":"Staff Feedback", "applications":"Applications"}
            for key, label in labels.items():
                found = channels.get(key, [])
                value = "\n".join(f"<#{item['id']}> ({item['id']})" for item in found) if found else "No matching channel detected."
                section(embed, label, value, inline=True)
        elif page == "permissions":
            me = guild.me
            permissions = me.guild_permissions if me else None
            checks = [
                ("View Channels", bool(permissions and permissions.view_channel)),
                ("Send Messages", bool(permissions and permissions.send_messages)),
                ("Embed Links", bool(permissions and permissions.embed_links)),
                ("Manage Roles", bool(permissions and permissions.manage_roles)),
                ("Moderate Members", bool(permissions and permissions.moderate_members)),
                ("Manage Channels", bool(permissions and permissions.manage_channels)),
            ]
            embed = make_embed("OAKRIDGE | PERMISSION AUDIT", "Basic permission checks for the bot's server member.", status="info")
            section(embed, "Permission checks", "\n".join(f"{'✅' if ok else '⚠️'} {name}" for name, ok in checks))
            if me:
                section(embed, "Bot highest role", f"{me.top_role.mention} (position {me.top_role.position})")
            section(embed, "Role hierarchy", "The bot's highest role must be above every role it assigns. Channel-specific overwrites may still restrict access.")
        else:
            embed = make_embed("OAKRIDGE | CONTROL CENTER", f"Configuration for **{guild.name}**.", status="info")
            section(embed, "Detected roles", str(sum(len(v) for v in roles.values())), inline=True)
            section(embed, "Detected channels", str(sum(len(v) for v in channels.values())), inline=True)
            section(embed, "Safety", "Discovery is read-only. The bot will not delete, rename, reorder or assign existing server roles.")
            section(embed, "Next step", "Review the matches and permission audit. Configure missing items before enabling workflows.")
        await interaction.response.edit_message(embed=embed, view=ConfigView(self, interaction.user.id))

    @app_commands.command(name="config", description="Open the interactive server configuration and discovery panel.")
    @app_commands.guild_only()
    async def config(self, interaction: discord.Interaction):
        if not self.is_admin(interaction.user):
            await interaction.response.send_message(embed=error_embed("Access restricted", "Manage Server or Administrator permission is required."), ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        roles, channels = await self.scan(interaction.guild)
        embed = make_embed("OAKRIDGE | CONTROL CENTER", f"Initial scan completed for **{interaction.guild.name}**.", status="success")
        section(embed, "Detected roles", str(sum(len(v) for v in roles.values())), inline=True)
        section(embed, "Detected channels", str(sum(len(v) for v in channels.values())), inline=True)
        section(embed, "Review required", "Use the menu to inspect matches. No server roles or channels have been changed.")
        await interaction.followup.send(embed=embed, view=ConfigView(self, interaction.user.id), ephemeral=True)

    @app_commands.command(name="configscan", description="Refresh the read-only scan of server roles and channels.")
    @app_commands.guild_only()
    async def configscan(self, interaction: discord.Interaction):
        if not self.is_admin(interaction.user):
            await interaction.response.send_message(embed=error_embed("Access restricted", "Manage Server or Administrator permission is required."), ephemeral=True)
            return
        roles, channels = await self.scan(interaction.guild)
        embed = success_embed("Server scan completed", "The latest role and channel matches are saved for administrator review.")
        section(embed, "Roles detected", str(sum(len(v) for v in roles.values())), inline=True)
        section(embed, "Channels detected", str(sum(len(v) for v in channels.values())), inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Configuration(bot))
