import discord
import aiosqlite
from discord import app_commands
from discord.ext import commands

from config import DATABASE_PATH, ROLES, CHANNELS
from embeds import success_embed, error_embed, warning_embed, section, audit_embed

class TerminationConfirm(discord.ui.View):
    def __init__(self, cog, actor_id, target_id, reason):
        super().__init__(timeout=60)
        self.cog = cog
        self.actor_id = actor_id
        self.target_id = target_id
        self.reason = reason

    @discord.ui.button(label="Confirm termination", style=discord.ButtonStyle.danger, emoji="⚠️")
    async def confirm(self, interaction, button):
        if interaction.user.id != self.actor_id:
            await interaction.response.send_message("Only the HR member who opened this confirmation can approve it.", ephemeral=True)
            return
        await self.cog.complete_termination(interaction, self.target_id, self.reason)
        for child in self.children:
            child.disabled = True
        await interaction.edit_original_response(view=self)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        if interaction.user.id != self.actor_id:
            await interaction.response.send_message("This confirmation belongs to another HR member.", ephemeral=True)
            return
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=warning_embed("Termination cancelled", "No staff roles were changed."), view=self)

class StaffAdministration(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def has_hr_access(self, member):
        allowed = {ROLES.get("hr"), ROLES.get("shr"), ROLES.get("management"), ROLES.get("developer"), ROLES.get("founder")}
        return member.guild_permissions.administrator or any(role.id in allowed for role in member.roles)

    async def log(self, guild, embed):
        channel_id = CHANNELS.get("bot_logs")
        channel = guild.get_channel(channel_id) if channel_id else None
        if channel:
            try:
                await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass

    @app_commands.command(name="voidinfraction", description="Void an infraction while preserving its audit record.")
    @app_commands.guild_only()
    async def voidinfraction(self, interaction: discord.Interaction, infraction_id: int, reason: str):
        if not self.has_hr_access(interaction.user):
            await interaction.response.send_message(embed=error_embed("Access restricted", "HR permissions or higher are required."), ephemeral=True)
            return
        reason = reason.strip()
        if not reason:
            await interaction.response.send_message(embed=warning_embed("Reason required", "Provide a reason for voiding this record."), ephemeral=True)
            return
        async with aiosqlite.connect(DATABASE_PATH) as db:
            cursor = await db.execute(
                "SELECT user_id, infraction_type, voided_at FROM infractions WHERE id = ? AND guild_id = ?",
                (infraction_id, interaction.guild_id),
            )
            record = await cursor.fetchone()
            if not record:
                await interaction.response.send_message(embed=error_embed("Record not found", "No infraction with that ID exists in this server."), ephemeral=True)
                return
            if record[2]:
                await interaction.response.send_message(embed=warning_embed("Already voided", "This infraction has already been voided."), ephemeral=True)
                return
            await db.execute(
                "UPDATE infractions SET voided_by = ?, void_reason = ?, voided_at = CURRENT_TIMESTAMP WHERE id = ? AND guild_id = ?",
                (interaction.user.id, reason, infraction_id, interaction.guild_id),
            )
            await db.execute(
                "INSERT INTO staff_history (guild_id, user_id, actor_id, action, details) VALUES (?, ?, ?, ?, ?)",
                (interaction.guild_id, record[0], interaction.user.id, "Infraction voided", "Infraction #" + str(infraction_id) + " (" + record[1] + "). Reason: " + reason),
            )
            await db.commit()
        target = interaction.guild.get_member(record[0])
        embed = success_embed("Infraction voided", "The original record remains in staff history and is marked as void.", actor=interaction.user, target=target, category=record[1])
        section(embed, "Record", "#" + str(infraction_id))
        section(embed, "Void reason", reason)
        await self.log(interaction.guild, audit_embed("Infraction voided", interaction.user, target=target, reference="INF-" + str(infraction_id).zfill(5), reason=reason, category=record[1], status="warning"))
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def complete_termination(self, interaction, target_id, reason):
        target = interaction.guild.get_member(target_id)
        if target is None:
            await interaction.response.send_message(embed=error_embed("Member not found", "The staff member is no longer in this server."), ephemeral=True)
            return
        actor = interaction.user
        if target.id == actor.id or (not actor.guild_permissions.administrator and target.top_role >= actor.top_role):
            await interaction.response.send_message(embed=error_embed("Hierarchy restriction", "You cannot terminate yourself or a member with an equal or higher role."), ephemeral=True)
            return
        bot_member = interaction.guild.me
        staff_role_ids = set(ROLES.values())
        removable = [role for role in target.roles if role.id in staff_role_ids and not role.is_default()]
        if any(bot_member is None or role >= bot_member.top_role for role in removable):
            await interaction.response.send_message(embed=error_embed("Bot role hierarchy", "Move the bot's highest role above the configured staff roles. No roles were removed."), ephemeral=True)
            return
        try:
            if removable:
                await target.remove_roles(*removable, reason="Staff termination by " + str(actor) + ": " + reason)
        except (discord.Forbidden, discord.HTTPException):
            await interaction.response.send_message(embed=error_embed("Termination failed", "Discord could not remove the configured staff roles. Check permissions and role hierarchy."), ephemeral=True)
            return
        details = "Removed staff roles: " + (", ".join(role.name for role in removable) if removable else "No configured staff roles found") + ". Reason: " + reason
        async with aiosqlite.connect(DATABASE_PATH) as db:
            await db.execute(
                "INSERT INTO staff_history (guild_id, user_id, actor_id, action, details) VALUES (?, ?, ?, ?, ?)",
                (interaction.guild_id, target.id, actor.id, "Termination", details),
            )
            await db.commit()
        embed = success_embed("Staff termination recorded", target.mention + "'s configured staff roles have been removed.", actor=actor, target=target, category="Termination")
        section(embed, "Reason", reason)
        section(embed, "Roles removed", ", ".join(role.mention for role in removable) if removable else "No configured staff roles were present.")
        await self.log(interaction.guild, audit_embed("Staff termination", actor, target=target, reason=reason, details=details, category="Staff management", status="warning"))
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="staffterminate", description="Begin a confirmed staff termination workflow.")
    @app_commands.guild_only()
    async def staffterminate(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        if not self.has_hr_access(interaction.user):
            await interaction.response.send_message(embed=error_embed("Access restricted", "HR permissions or higher are required."), ephemeral=True)
            return
        if member.id == interaction.user.id or (not interaction.user.guild_permissions.administrator and member.top_role >= interaction.user.top_role):
            await interaction.response.send_message(embed=error_embed("Hierarchy restriction", "You cannot terminate yourself or a member with an equal or higher role."), ephemeral=True)
            return
        reason = reason.strip()
        if not reason:
            await interaction.response.send_message(embed=warning_embed("Reason required", "Provide a documented reason before proceeding."), ephemeral=True)
            return
        embed = warning_embed("Confirm staff termination", "This will remove the target's configured staff roles and create a permanent staff-history entry. Nothing changes until you confirm.", actor=interaction.user, target=member, category="Termination")
        section(embed, "Reason", reason)
        await interaction.response.send_message(embed=embed, view=TerminationConfirm(self, interaction.user.id, member.id, reason), ephemeral=True)

    @app_commands.command(name="staffretire", description="Record a voluntary staff retirement without changing roles.")
    @app_commands.guild_only()
    async def staffretire(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        if not self.has_hr_access(interaction.user):
            await interaction.response.send_message(embed=error_embed("Access restricted", "HR permissions or higher are required."), ephemeral=True)
            return
        reason = reason.strip()
        if not reason:
            await interaction.response.send_message(embed=warning_embed("Reason required", "Provide a reason for the retirement record."), ephemeral=True)
            return
        async with aiosqlite.connect(DATABASE_PATH) as db:
            await db.execute(
                "INSERT INTO staff_history (guild_id, user_id, actor_id, action, details) VALUES (?, ?, ?, ?, ?)",
                (interaction.guild_id, member.id, interaction.user.id, "Retirement", reason),
            )
            await db.commit()
        await self.log(interaction.guild, audit_embed("Staff retirement", interaction.user, target=member, reason=reason, category="Staff management"))
        await interaction.response.send_message(embed=success_embed("Retirement recorded", "A retirement record has been created. No roles were changed.", actor=interaction.user, target=member, category="Retirement"), ephemeral=True)

async def setup(bot):
    await bot.add_cog(StaffAdministration(bot))
