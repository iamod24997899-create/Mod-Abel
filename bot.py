import os
import asyncio
import re
import random
import sqlite3
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands
from discord import app_commands


# =========================================================
# CONFIG
# =========================================================

TOKEN = os.getenv("MEMBERCOUNT_TOKEN")

# Only this Discord account receives the owner permission bypass.
OWNER_USER_ID = 899026686581039144

if not TOKEN:
    raise RuntimeError("MEMBERCOUNT_TOKEN is not set.")

PREFIX_DB = "prefixes.db"
MESSAGES_DB = "messages.db"
AFK_DB = "afk.db"
WARNINGS_DB = "warnings.db"
WELCOME_LEAVE_DB = "welcome_leave.db"

MAX_WARNINGS = 3
WARNING_TIMEOUT_SECONDS = 60 * 60
MAX_MUTE_SECONDS = 28 * 24 * 60 * 60


# =========================================================
# INTENTS
# =========================================================

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.message_content = True
intents.presences = True


# =========================================================
# PREFIX DATABASE
# =========================================================

def init_prefix_db():
    with sqlite3.connect(PREFIX_DB) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS prefixes (
                guild_id INTEGER PRIMARY KEY,
                prefix TEXT NOT NULL
            )
        """)
        conn.commit()


def get_prefix(guild_id):
    with sqlite3.connect(PREFIX_DB) as conn:
        row = conn.execute(
            "SELECT prefix FROM prefixes WHERE guild_id = ?",
            (guild_id,)
        ).fetchone()

    return row[0] if row else "?"


def set_prefix(guild_id, prefix):
    with sqlite3.connect(PREFIX_DB) as conn:
        conn.execute("""
            INSERT INTO prefixes (guild_id, prefix)
            VALUES (?, ?)
            ON CONFLICT(guild_id)
            DO UPDATE SET prefix = excluded.prefix
        """, (guild_id, prefix))
        conn.commit()


def get_bot_prefix(bot, message):
    if message.guild is None:
        return "?"

    return get_prefix(message.guild.id)


# =========================================================
# MESSAGE DATABASE
# =========================================================

def init_messages_db():

    with sqlite3.connect(MESSAGES_DB) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS message_adjustments (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                period TEXT NOT NULL,
                amount INTEGER NOT NULL,
                reference_real INTEGER NOT NULL DEFAULT 0,
                period_start TEXT,
                PRIMARY KEY (guild_id, user_id, period)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS message_settings (
                guild_id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1
            )
        """)

        conn.commit()


def messages_enabled(guild_id):

    with sqlite3.connect(MESSAGES_DB) as conn:
        row = conn.execute("""
            SELECT enabled
            FROM message_settings
            WHERE guild_id = ?
        """, (guild_id,)).fetchone()

    if row is None:
        return True

    return bool(row[0])


def set_messages_enabled(guild_id, enabled):

    with sqlite3.connect(MESSAGES_DB) as conn:
        conn.execute("""
            INSERT INTO message_settings (
                guild_id,
                enabled
            )
            VALUES (?, ?)
            ON CONFLICT(guild_id)
            DO UPDATE SET enabled = excluded.enabled
        """, (
            guild_id,
            1 if enabled else 0
        ))

        conn.commit()


# =========================================================
# AFK DATABASE
# =========================================================

def init_afk_db():

    with sqlite3.connect(AFK_DB) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS afk (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                original_nick TEXT,
                PRIMARY KEY (guild_id, user_id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS afk_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                afk_user_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.commit()


# =========================================================
# WARNINGS DATABASE
# =========================================================

def init_warnings_db():

    with sqlite3.connect(WARNINGS_DB) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS warnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.commit()


# =========================================================
# WELCOME / LEAVE DATABASE
# =========================================================

def init_welcome_leave_db():

    with sqlite3.connect(WELCOME_LEAVE_DB) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS welcome_settings (
                guild_id INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS leave_settings (
                guild_id INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS autorole_settings (
                guild_id INTEGER PRIMARY KEY,
                role_id INTEGER NOT NULL
            )
        """)

        conn.commit()


def set_welcome_channel(guild_id, channel_id):

    with sqlite3.connect(WELCOME_LEAVE_DB) as conn:

        conn.execute("""
            INSERT INTO welcome_settings (
                guild_id,
                channel_id
            )
            VALUES (?, ?)
            ON CONFLICT(guild_id)
            DO UPDATE SET channel_id = excluded.channel_id
        """, (
            guild_id,
            channel_id
        ))

        conn.commit()


def set_leave_channel(guild_id, channel_id):

    with sqlite3.connect(WELCOME_LEAVE_DB) as conn:

        conn.execute("""
            INSERT INTO leave_settings (
                guild_id,
                channel_id
            )
            VALUES (?, ?)
            ON CONFLICT(guild_id)
            DO UPDATE SET channel_id = excluded.channel_id
        """, (
            guild_id,
            channel_id
        ))

        conn.commit()


def get_welcome_channel(guild_id):

    with sqlite3.connect(WELCOME_LEAVE_DB) as conn:
        row = conn.execute("""
            SELECT channel_id
            FROM welcome_settings
            WHERE guild_id = ?
        """, (guild_id,)).fetchone()

    return row[0] if row else None


def get_leave_channel(guild_id):

    with sqlite3.connect(WELCOME_LEAVE_DB) as conn:
        row = conn.execute("""
            SELECT channel_id
            FROM leave_settings
            WHERE guild_id = ?
        """, (guild_id,)).fetchone()

    return row[0] if row else None


# =========================================================
# INIT DATABASES
# =========================================================

init_prefix_db()
init_messages_db()
init_afk_db()
init_warnings_db()
init_welcome_leave_db()


# =========================================================
# BOT
# =========================================================

class MyBot(commands.Bot):

    async def setup_hook(self):
        init_giveaway_db()
        self.add_view(GiveawayView())
        self.giveaway_auto_task = asyncio.create_task(giveaway_auto_end_loop(self))

        print("🔄 Syncing global slash commands...")

        try:
            synced = await self.tree.sync()
            print(f"✅ {len(synced)} global commands synced.")

        except Exception as e:
            print(f"❌ Slash command sync error: {e}")


bot = MyBot(
    command_prefix=get_bot_prefix,
    intents=intents,
    help_command=None
)


def has_permissions_or_owner(**required_permissions):
    """Prefix-command check: the configured owner bypasses user permission checks."""
    async def predicate(ctx):
        if ctx.author.id == OWNER_USER_ID:
            return True
        if ctx.guild is None:
            return False
        permissions = ctx.author.guild_permissions
        return all(getattr(permissions, name, False) for name in required_permissions)
    return commands.check(predicate)


def app_has_permissions_or_owner(**required_permissions):
    """Slash-command check: the configured owner bypasses user permission checks."""
    async def predicate(interaction: discord.Interaction):
        if interaction.user.id == OWNER_USER_ID:
            return True
        if interaction.guild is None:
            return False
        permissions = interaction.user.guild_permissions
        return all(getattr(permissions, name, False) for name in required_permissions)
    return predicate


# =========================================================
# UTILS
# =========================================================

def utcnow():
    return datetime.now(timezone.utc)


async def asyncio_sleep(seconds):

    import asyncio

    await asyncio.sleep(seconds)


# =========================================================
# AUTOMATIC RANK DETECTION
# =========================================================

SPECIAL_ROLE_WORDS = {
    "verified", "verify", "verification",
    "vip",
    "booster", "boost", "nitro",
    "bot", "bots",
    "muted", "mute",
    "ticket", "tickets",
    "giveaway", "giveaways",
    "colour", "color",
    "custom",
    "media",
    "friend", "friends",
    "guest",
    "support", "supporter",
    "donator", "donate",
    "subscriber",
    "streamer", "youtuber",
    "content", "partner",
    "notification", "notifications",
    "ping",
    "announcement", "announcements",
    "private"
}


def looks_like_special_role(role):

    name = role.name.lower().strip()

    if role.is_default():
        return True

    if role.managed:
        return True

    for word in SPECIAL_ROLE_WORDS:
        if word in name:
            return True

    return False


def get_automatic_rank_roles(guild):

    roles = []

    for role in guild.roles:

        if role.is_default():
            continue

        if role.managed:
            continue

        if looks_like_special_role(role):
            continue

        roles.append(role)

    roles.sort(key=lambda role: role.position)

    return roles


def get_current_rank(member):

    rank_roles = get_automatic_rank_roles(member.guild)

    member_rank_roles = [
        role for role in member.roles
        if role in rank_roles
    ]

    if not member_rank_roles:
        return None

    return max(
        member_rank_roles,
        key=lambda role: role.position
    )


def get_promote_roles(member):

    guild = member.guild
    bot_member = guild.me

    if bot_member is None:
        return []

    rank_roles = get_automatic_rank_roles(guild)
    current_rank = get_current_rank(member)

    current_position = (
        current_rank.position
        if current_rank
        else -1
    )

    available = []

    for role in rank_roles:

        if role.position <= current_position:
            continue

        if role >= bot_member.top_role:
            continue

        available.append(role)

    available.sort(
        key=lambda role: role.position,
        reverse=True
    )

    return available


def get_demote_roles(member):

    guild = member.guild
    bot_member = guild.me

    if bot_member is None:
        return []

    rank_roles = get_automatic_rank_roles(guild)
    current_rank = get_current_rank(member)

    if current_rank is None:
        return []

    available = []

    for role in rank_roles:

        if role.position >= current_rank.position:
            continue

        if role >= bot_member.top_role:
            continue

        available.append(role)

    available.sort(
        key=lambda role: role.position,
        reverse=True
    )

    return available


# =========================================================
# PROMOTE / DEMOTE MENU
# =========================================================

class RoleSelect(discord.ui.Select):

    def __init__(self, target_member, action, roles, authorized_user_id, reason):

        self.target_member = target_member
        self.action = action
        self.authorized_user_id = authorized_user_id
        self.reason = reason

        options = []

        for role in roles[:25]:

            description = (
                "Promote to this rank"
                if action == "promote"
                else "Demote to this rank"
            )

            options.append(
                discord.SelectOption(
                    label=role.name[:100],
                    description=description,
                    value=str(role.id)
                )
            )

        super().__init__(
            placeholder="Select a rank...",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction):

        if interaction.user.id != self.authorized_user_id:
            await interaction.response.send_message(
                "❌ Only the person who opened this Promote/Demote menu can select a rank.",
                ephemeral=True
            )
            return

        role_id = int(self.values[0])

        new_role = interaction.guild.get_role(role_id)

        if new_role is None:

            await interaction.response.send_message(
                "❌ That role no longer exists.",
                ephemeral=True
            )

            return

        success, old_role, error = await change_member_rank(
            self.target_member,
            new_role,
            self.reason
        )

        if not success:

            await interaction.response.send_message(
                f"❌ {error}",
                ephemeral=True
            )

            return

        old_text = (
            old_role.mention
            if old_role
            else "None"
        )

        title = (
            "⬆️ Member Promoted"
            if self.action == "promote"
            else "⬇️ Member Demoted"
        )

        embed = discord.Embed(
            title=title,
            color=discord.Color.green()
        )

        if self.action == "promote":
            embed.description = (
                f"{self.target_member.mention} was promoted because they have "
                f"been active!\n\n"
                f"**Reason:** {self.reason}\n\n"
                f"**Previous rank:** {old_text}\n"
                f"**New rank:** {new_role.mention}\n\n"
                "Thanks for being active!"
            )
        else:
            embed.description = (
                f"{self.target_member.mention} was demoted.\n\n"
                f"**Reason:** {self.reason}\n\n"
                f"**Previous rank:** {old_text}\n"
                f"**New rank:** {new_role.mention}"
            )

        await interaction.response.edit_message(
            embed=embed,
            view=None
        )


class RolePanel(discord.ui.View):

    def __init__(self, target_member, action, roles, authorized_user_id, reason):

        super().__init__(timeout=60)

        self.target_member = target_member
        self.action = action
        self.authorized_user_id = authorized_user_id
        self.reason = reason

        self.add_item(
            RoleSelect(
                target_member,
                action,
                roles,
                authorized_user_id,
                reason
            )
        )

    @discord.ui.button(
        label="Cancel",
        style=discord.ButtonStyle.danger
    )
    async def cancel(self, interaction, button):

        if interaction.user.id != self.authorized_user_id:
            await interaction.response.send_message(
                "❌ Only the person who opened this Promote/Demote menu can cancel it.",
                ephemeral=True
            )
            return

        await interaction.response.edit_message(
            content="❌ Rank change cancelled.",
            embed=None,
            view=None
        )


async def change_member_rank(member, new_role, reason):

    guild = member.guild
    bot_member = guild.me

    if bot_member is None:
        return False, None, "I couldn't detect my bot role."

    if new_role >= bot_member.top_role:
        return False, None, (
            "I cannot manage that role because it is above my highest role."
        )

    if member == bot_member:
        return False, None, "I cannot change my own rank."

    if member.top_role >= bot_member.top_role:
        return False, None, (
            "I cannot change this user's rank because their highest "
            "role is equal to or above mine."
        )

    current_rank = get_current_rank(member)

    if current_rank == new_role:
        return False, current_rank, "The user already has that rank."

    if current_rank:

        try:

            await member.remove_roles(
                current_rank,
                reason=f"Promote/Demote: {reason[:450]}"
            )

        except discord.Forbidden:

            return False, current_rank, (
                "I don't have permission to remove the old rank."
            )

        except discord.HTTPException:

            return False, current_rank, (
                "Discord rejected the role change."
            )

    try:

        await member.add_roles(
            new_role,
            reason=f"Promote/Demote: {reason[:450]}"
        )

    except discord.Forbidden:

        if current_rank:
            try:
                await member.add_roles(
                    current_rank,
                    reason="Restoring previous rank"
                )
            except Exception:
                pass

        return False, current_rank, (
            "I don't have permission to add that rank."
        )

    except discord.HTTPException:

        if current_rank:
            try:
                await member.add_roles(
                    current_rank,
                    reason="Restoring previous rank"
                )
            except Exception:
                pass

        return False, current_rank, (
            "Discord rejected the role change."
        )

    return True, current_rank, None


async def open_rank_menu(source, member, action, reason):

    requester = (
        source.author
        if isinstance(source, commands.Context)
        else source.user
    )

    if requester.id == member.id:
        message = "❌ You cannot promote or demote yourself. Please select another member."
        if isinstance(source, discord.Interaction):
            await source.response.send_message(message, ephemeral=True)
        else:
            await source.send(message)
        return

    if action == "promote":

        roles = get_promote_roles(member)

        title = "⬆️ Promote Member"

        description = (
            f"Choose the new rank for **{member.display_name}**.\n\n"
            "Only ranks higher than their current rank are shown."
        )

    else:

        roles = get_demote_roles(member)

        title = "⬇️ Demote Member"

        description = (
            f"Choose the new rank for **{member.display_name}**.\n\n"
            "Only ranks lower than their current rank are shown."
        )

    if not roles:

        message = (
            "❌ No higher ranks are available."
            if action == "promote"
            else "❌ No lower ranks are available."
        )

        if isinstance(source, discord.Interaction):
            await source.response.send_message(
                message,
                ephemeral=True
            )
        else:
            await source.send(message)

        return

    current_rank = get_current_rank(member)

    embed = discord.Embed(
        title=title,
        description=description,
        color=discord.Color.blurple()
    )

    embed.add_field(
        name="Member",
        value=member.mention,
        inline=True
    )

    embed.add_field(
        name="Current rank",
        value=(
            current_rank.mention
            if current_rank
            else "No rank"
        ),
        inline=True
    )

    embed.add_field(
        name="Reason",
        value=reason[:1024],
        inline=False
    )

    embed.set_thumbnail(
        url=member.display_avatar.url
    )

    authorized_user_id = (
        source.author.id
        if isinstance(source, commands.Context)
        else source.user.id
    )

    view = RolePanel(
        member,
        action,
        roles,
        authorized_user_id,
        reason
    )

    if isinstance(source, discord.Interaction):

        await source.response.send_message(
            embed=embed,
            view=view,
            ephemeral=True
        )

    else:

        await source.send(
            embed=embed,
            view=view
        )


# =========================================================
# MEMBER COUNT
# =========================================================

@bot.command(name="membercount")
async def membercount_prefix(ctx):

    await ctx.send(
        f"👥 **{ctx.guild.member_count:,} members**"
    )


@bot.tree.command(
    name="membercount",
    description="Show the server member count."
)
async def membercount_slash(interaction):

    await interaction.response.send_message(
        f"👥 **{interaction.guild.member_count:,} members**"
    )


# =========================================================
# BAN
# =========================================================

class BanTargetConverter(commands.Converter):

    async def convert(self, ctx, argument):

        argument = argument.strip()

        mention_match = re.fullmatch(
            r"<@!?(\d+)>",
            argument
        )

        if mention_match:
            user_id = int(mention_match.group(1))

        elif argument.isdigit():
            user_id = int(argument)

        else:
            raise commands.BadArgument(
                "Use a member mention or a Discord user ID."
            )

        member = ctx.guild.get_member(user_id)

        if member is not None:
            return member

        return discord.Object(id=user_id)


async def get_ban_target(guild, user_id):

    member = guild.get_member(user_id)

    if member is not None:
        return member

    return discord.Object(id=user_id)


@bot.command(name="ban")
@has_permissions_or_owner(ban_members=True)
async def ban_prefix(
    ctx,
    target: BanTargetConverter,
    *,
    reason="No reason provided"
):

    target_id = target.id

    if target_id == ctx.author.id:

        await ctx.send(
            "❌ You cannot ban yourself."
        )

        return

    if isinstance(target, discord.Member):

        if target == ctx.guild.me:

            await ctx.send(
                "❌ You cannot ban the bot."
            )

            return

        if target.top_role >= ctx.guild.me.top_role:

            await ctx.send(
                "❌ I cannot ban this user because their highest "
                "role is equal to or above mine."
            )

            return

    try:

        await ctx.guild.ban(
            target,
            reason=f"{reason} | By {ctx.author}"
        )

        if isinstance(target, discord.Member):
            display_name = str(target)
        else:
            display_name = f"User ID `{target.id}`"

        await ctx.send(
            f"🔨 **{display_name}** has been banned.\n"
            f"Reason: **{reason}**"
        )

    except discord.NotFound:

        await ctx.send(
            "❌ That Discord user ID does not exist."
        )

    except discord.Forbidden:

        await ctx.send(
            "❌ I don't have permission to ban that user."
        )

    except discord.HTTPException as e:

        await ctx.send(
            f"❌ Discord rejected the ban: `{e}`"
        )


@bot.tree.command(
    name="ban",
    description="Ban a member or a Discord user by ID."
)
@app_commands.describe(
    member="Member currently in the server",
    user_id="Discord user ID, including users who are not in the server",
    reason="Reason for the ban"
)
@app_commands.check(app_has_permissions_or_owner(ban_members=True))
async def ban_slash(
    interaction,
    member: discord.Member | None = None,
    user_id: str | None = None,
    reason: str = "No reason provided"
):

    if member is None and user_id is None:

        await interaction.response.send_message(
            "❌ Select a member or enter a Discord user ID.",
            ephemeral=True
        )

        return

    if member is not None and user_id is not None:

        await interaction.response.send_message(
            "❌ Use either a member or a user ID, not both.",
            ephemeral=True
        )

        return

    if member is not None:

        target_id = member.id
        target = member

    else:

        if not user_id.isdigit():

            await interaction.response.send_message(
                "❌ Invalid Discord user ID.",
                ephemeral=True
            )

            return

        target_id = int(user_id)

        if target_id == interaction.user.id:

            await interaction.response.send_message(
                "❌ You cannot ban yourself.",
                ephemeral=True
            )

            return

        target = await get_ban_target(
            interaction.guild,
            target_id
        )

    if target_id == interaction.user.id:

        await interaction.response.send_message(
            "❌ You cannot ban yourself.",
            ephemeral=True
        )

        return

    if isinstance(target, discord.Member):

        if target == interaction.guild.me:

            await interaction.response.send_message(
                "❌ You cannot ban the bot.",
                ephemeral=True
            )

            return

        if target.top_role >= interaction.guild.me.top_role:

            await interaction.response.send_message(
                "❌ I cannot ban this user because their highest "
                "role is equal to or above mine.",
                ephemeral=True
            )

            return

    try:

        await interaction.guild.ban(
            target,
            reason=f"{reason} | By {interaction.user}"
        )

        if isinstance(target, discord.Member):
            display_name = str(target)
        else:
            display_name = f"User ID `{target.id}`"

        await interaction.response.send_message(
            f"🔨 **{display_name}** has been banned.\n"
            f"Reason: **{reason}**"
        )

    except discord.NotFound:

        await interaction.response.send_message(
            "❌ That Discord user ID does not exist.",
            ephemeral=True
        )

    except discord.Forbidden:

        await interaction.response.send_message(
            "❌ I don't have permission to ban that user.",
            ephemeral=True
        )

    except discord.HTTPException as e:

        await interaction.response.send_message(
            f"❌ Discord rejected the ban: `{e}`",
            ephemeral=True
        )


# =========================================================
# KICK
# =========================================================

@bot.command(name="kick")
@has_permissions_or_owner(kick_members=True)
async def kick_prefix(
    ctx,
    member: discord.Member,
    *,
    reason="No reason provided"
):

    if member == ctx.author:

        await ctx.send(
            "❌ You cannot kick yourself."
        )

        return

    try:

        await member.kick(
            reason=f"{reason} | By {ctx.author}"
        )

        await ctx.send(
            f"👢 **{member}** has been kicked.\n"
            f"Reason: **{reason}**"
        )

    except discord.Forbidden:

        await ctx.send(
            "❌ I don't have permission to kick that user."
        )


@bot.tree.command(
    name="kick",
    description="Kick a member."
)
@app_commands.describe(
    member="Member to kick",
    reason="Reason for the kick"
)
@app_commands.check(app_has_permissions_or_owner(kick_members=True))
async def kick_slash(
    interaction,
    member: discord.Member,
    reason: str = "No reason provided"
):

    if member == interaction.user:

        await interaction.response.send_message(
            "❌ You cannot kick yourself.",
            ephemeral=True
        )

        return

    try:

        await member.kick(
            reason=f"{reason} | By {interaction.user}"
        )

        await interaction.response.send_message(
            f"👢 **{member}** has been kicked.\n"
            f"Reason: **{reason}**"
        )

    except discord.Forbidden:

        await interaction.response.send_message(
            "❌ I don't have permission to kick that user.",
            ephemeral=True
        )


# =========================================================
# UNBAN
# =========================================================

@bot.command(name="unban")
@has_permissions_or_owner(ban_members=True)
async def unban_prefix(ctx, user_id: int):

    try:

        user = await bot.fetch_user(user_id)

        await ctx.guild.unban(user)

        await ctx.send(
            f"✅ **{user}** has been unbanned."
        )

    except discord.NotFound:

        await ctx.send(
            "❌ User is not banned or does not exist."
        )

    except discord.Forbidden:

        await ctx.send(
            "❌ I don't have permission to unban that user."
        )


@bot.tree.command(
    name="unban",
    description="Unban a user by ID."
)
@app_commands.describe(
    user_id="Discord user ID"
)
@app_commands.check(app_has_permissions_or_owner(ban_members=True))
async def unban_slash(interaction, user_id: str):

    try:

        user = await bot.fetch_user(
            int(user_id)
        )

        await interaction.guild.unban(user)

        await interaction.response.send_message(
            f"✅ **{user}** has been unbanned."
        )

    except ValueError:

        await interaction.response.send_message(
            "❌ Invalid user ID.",
            ephemeral=True
        )

    except discord.NotFound:

        await interaction.response.send_message(
            "❌ User is not banned or does not exist.",
            ephemeral=True
        )

    except discord.Forbidden:

        await interaction.response.send_message(
            "❌ I don't have permission to unban that user.",
            ephemeral=True
        )


# =========================================================
# SET NICK
# =========================================================

async def change_nickname(member, nickname):

    guild = member.guild

    if guild.me is None:

        return False, "I couldn't detect my bot role."

    if member.top_role >= guild.me.top_role:

        return False, (
            "I cannot change this user's nickname because their highest "
            "role is equal to or above mine."
        )

    try:

        await member.edit(
            nick=nickname,
            reason="Nickname changed by moderation bot"
        )

        return True, None

    except discord.Forbidden:

        return False, (
            "I don't have permission to change this nickname."
        )

    except discord.HTTPException:

        return False, (
            "Discord rejected the nickname change."
        )


@bot.command(name="setnick")
@has_permissions_or_owner(manage_nicknames=True)
async def setnick_prefix(
    ctx,
    member: discord.Member,
    *,
    nickname: str
):

    # Allow names with spaces to be wrapped in straight or curly quotes.
    nickname = nickname.strip()
    if len(nickname) >= 2 and (
        (nickname[0] == nickname[-1] and nickname[0] in ('"', "'"))
        or (nickname[0] == '“' and nickname[-1] == '”')
    ):
        nickname = nickname[1:-1].strip()

    success, error = await change_nickname(
        member,
        nickname
    )

    if not success:

        await ctx.send(f"❌ {error}")
        return

    await ctx.send(
        f"✅ Changed **{member}**'s nickname to **{nickname}**."
    )


@bot.tree.command(
    name="setnick",
    description="Change a member's nickname."
)
@app_commands.describe(
    member="Member",
    nickname="New nickname"
)
@app_commands.check(app_has_permissions_or_owner(manage_nicknames=True))
async def setnick_slash(
    interaction,
    member: discord.Member,
    nickname: str
):

    success, error = await change_nickname(
        member,
        nickname
    )

    if not success:

        await interaction.response.send_message(
            f"❌ {error}",
            ephemeral=True
        )

        return

    await interaction.response.send_message(
        f"✅ Changed **{member}**'s nickname to **{nickname}**."
    )


@bot.command(name="nick")
async def nick_prefix(ctx):

    await ctx.send(
        "Use `?setnick @user nickname` to change a nickname."
    )


# =========================================================
# PURGE
# =========================================================

@bot.command(name="purge")
@has_permissions_or_owner(manage_messages=True)
async def purge_prefix(ctx, amount: int):

    if amount < 1 or amount > 100:

        await ctx.send(
            "❌ Amount must be between 1 and 100."
        )

        return

    deleted = await ctx.channel.purge(
        limit=amount + 1
    )

    msg = await ctx.send(
        f"🧹 Deleted **{len(deleted) - 1} messages**."
    )

    await asyncio_sleep(3)

    try:
        await msg.delete()
    except Exception:
        pass


@bot.tree.command(
    name="purge",
    description="Delete messages."
)
@app_commands.describe(
    amount="Number of messages to delete"
)
@app_commands.check(app_has_permissions_or_owner(manage_messages=True))
async def purge_slash(interaction, amount: int):

    if amount < 1 or amount > 100:

        await interaction.response.send_message(
            "❌ Amount must be between 1 and 100.",
            ephemeral=True
        )

        return

    await interaction.response.defer(
        ephemeral=True
    )

    deleted = await interaction.channel.purge(
        limit=amount
    )

    await interaction.followup.send(
        f"🧹 Deleted **{len(deleted)} messages**."
    )


# =========================================================
# PREFIX
# =========================================================

@bot.command(name="prefix")
@has_permissions_or_owner(administrator=True)
async def prefix_prefix(ctx, new_prefix: str):

    if len(new_prefix) > 5:

        await ctx.send(
            "❌ Prefix must be 5 characters or less."
        )

        return

    set_prefix(
        ctx.guild.id,
        new_prefix
    )

    await ctx.send(
        f"✅ Prefix changed to `{new_prefix}`."
    )


@bot.tree.command(
    name="prefix",
    description="Change the server prefix."
)
@app_commands.describe(
    new_prefix="New prefix"
)
@app_commands.check(app_has_permissions_or_owner(administrator=True))
async def prefix_slash(
    interaction,
    new_prefix: str
):

    if len(new_prefix) > 5:

        await interaction.response.send_message(
            "❌ Prefix must be 5 characters or less.",
            ephemeral=True
        )

        return

    set_prefix(
        interaction.guild.id,
        new_prefix
    )

    await interaction.response.send_message(
        f"✅ Prefix changed to `{new_prefix}`."
    )


# =========================================================
# MESSAGE STATS
# =========================================================

def get_period_start(period):

    now = utcnow()

    if period == "today":

        return now.replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0
        )

    if period == "week":

        monday = now - timedelta(
            days=now.weekday()
        )

        return monday.replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0
        )

    if period == "month":

        return now.replace(
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0
        )

    return None


def get_real_messages(guild_id, user_id, period):

    with sqlite3.connect(MESSAGES_DB) as conn:

        if period == "total":

            row = conn.execute("""
                SELECT COUNT(*)
                FROM messages
                WHERE guild_id = ?
                AND user_id = ?
            """, (
                guild_id,
                user_id
            )).fetchone()

        else:

            start = get_period_start(period)

            row = conn.execute("""
                SELECT COUNT(*)
                FROM messages
                WHERE guild_id = ?
                AND user_id = ?
                AND created_at >= ?
            """, (
                guild_id,
                user_id,
                start.isoformat()
            )).fetchone()

    return row[0] if row else 0


def get_adjustment(guild_id, user_id, period):

    with sqlite3.connect(MESSAGES_DB) as conn:

        row = conn.execute("""
            SELECT amount
            FROM message_adjustments
            WHERE guild_id = ?
            AND user_id = ?
            AND period = ?
        """, (
            guild_id,
            user_id,
            period
        )).fetchone()

    return row[0] if row else 0


def get_message_count(guild_id, user_id, period):

    real = get_real_messages(
        guild_id,
        user_id,
        period
    )

    adjustment = get_adjustment(
        guild_id,
        user_id,
        period
    )

    return max(0, real + adjustment)


def set_message_count(
    guild_id,
    user_id,
    period,
    target
):

    real = get_real_messages(
        guild_id,
        user_id,
        period
    )

    adjustment = target - real

    with sqlite3.connect(MESSAGES_DB) as conn:

        conn.execute("""
            INSERT INTO message_adjustments (
                guild_id,
                user_id,
                period,
                amount,
                reference_real,
                period_start
            )
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id, period)
            DO UPDATE SET
                amount = excluded.amount,
                reference_real = excluded.reference_real,
                period_start = excluded.period_start
        """, (
            guild_id,
            user_id,
            period,
            adjustment,
            real,
            (
                get_period_start(period).isoformat()
                if period != "total"
                else None
            )
        ))

        conn.commit()


def normalize_period(period):

    aliases = {
        "today": "today",
        "day": "today",
        "d": "today",
        "week": "week",
        "weekly": "week",
        "w": "week",
        "month": "month",
        "monthly": "month",
        "m": "month",
        "total": "total",
        "year": "total",
        "all": "total"
    }

    return aliases.get(
        period.lower()
    )


def message_stats_embed(guild, member):

    today = get_message_count(
        guild.id,
        member.id,
        "today"
    )

    week = get_message_count(
        guild.id,
        member.id,
        "week"
    )

    month = get_message_count(
        guild.id,
        member.id,
        "month"
    )

    total = get_message_count(
        guild.id,
        member.id,
        "total"
    )

    embed = discord.Embed(
        title=f"📊 Message Activity — {member.display_name}",
        color=discord.Color.blurple()
    )

    embed.add_field(
        name="Today",
        value=f"`{today:,}`",
        inline=True
    )

    embed.add_field(
        name="This Week",
        value=f"`{week:,}`",
        inline=True
    )

    embed.add_field(
        name="This Month",
        value=f"`{month:,}`",
        inline=True
    )

    embed.add_field(
        name="Total",
        value=f"`{total:,}`",
        inline=False
    )

    embed.set_thumbnail(
        url=member.display_avatar.url
    )

    return embed


@bot.command(name="am")
async def am_prefix(
    ctx,
    member: discord.Member = None
):

    member = member or ctx.author

    await ctx.send(
        embed=message_stats_embed(
            ctx.guild,
            member
        )
    )


@bot.tree.command(
    name="am",
    description="View message activity."
)
@app_commands.describe(
    member="Member to check"
)
async def am_slash(
    interaction,
    member: discord.Member | None = None
):

    member = member or interaction.user

    await interaction.response.send_message(
        embed=message_stats_embed(
            interaction.guild,
            member
        )
    )


# =========================================================
# ASET
# =========================================================

@bot.command(name="aset")
@has_permissions_or_owner(administrator=True)
async def aset_prefix(
    ctx,
    period: str,
    amount: int,
    member: discord.Member = None
):

    member = member or ctx.author

    period = normalize_period(period)

    if period is None:

        await ctx.send(
            "❌ Period must be `today`, `week`, `month` or `total`."
        )

        return

    if amount < 0:

        await ctx.send(
            "❌ Amount cannot be negative."
        )

        return

    set_message_count(
        ctx.guild.id,
        member.id,
        period,
        amount
    )

    await ctx.send(
        f"✅ Set **{period}** messages for "
        f"**{member.display_name}** to **{amount:,}**."
    )


@bot.tree.command(
    name="aset",
    description="Set message statistics."
)
@app_commands.describe(
    period="today, week, month or total",
    amount="New amount",
    member="Member"
)
@app_commands.check(app_has_permissions_or_owner(administrator=True))
async def aset_slash(
    interaction,
    period: str,
    amount: int,
    member: discord.Member | None = None
):

    member = member or interaction.user

    period = normalize_period(period)

    if period is None:

        await interaction.response.send_message(
            "❌ Period must be `today`, `week`, `month` or `total`.",
            ephemeral=True
        )

        return

    if amount < 0:

        await interaction.response.send_message(
            "❌ Amount cannot be negative.",
            ephemeral=True
        )

        return

    set_message_count(
        interaction.guild.id,
        member.id,
        period,
        amount
    )

    await interaction.response.send_message(
        f"✅ Set **{period}** messages for "
        f"**{member.display_name}** to **{amount:,}**."
    )


# =========================================================
# ENABLE / DISABLE MESSAGE COUNTING
# =========================================================

@bot.command(name="aenable")
@has_permissions_or_owner(administrator=True)
async def aenable_prefix(ctx):

    set_messages_enabled(
        ctx.guild.id,
        True
    )

    await ctx.send(
        "✅ Message activity counting is now **enabled**."
    )


@bot.tree.command(
    name="aenable",
    description="Enable message activity counting."
)
@app_commands.check(app_has_permissions_or_owner(administrator=True))
async def aenable_slash(interaction):

    set_messages_enabled(
        interaction.guild.id,
        True
    )

    await interaction.response.send_message(
        "✅ Message activity counting is now **enabled**."
    )


@bot.command(name="adesable")
@has_permissions_or_owner(administrator=True)
async def adesable_prefix(ctx):

    set_messages_enabled(
        ctx.guild.id,
        False
    )

    await ctx.send(
        "⛔ Message activity counting is now **disabled**."
    )


@bot.tree.command(
    name="adesable",
    description="Disable message activity counting."
)
@app_commands.check(app_has_permissions_or_owner(administrator=True))
async def adesable_slash(interaction):

    set_messages_enabled(
        interaction.guild.id,
        False
    )

    await interaction.response.send_message(
        "⛔ Message activity counting is now **disabled**."
    )


# =========================================================
# AFK
# =========================================================

async def set_afk(source, member, reason):

    guild = member.guild

    with sqlite3.connect(AFK_DB) as conn:

        existing = conn.execute("""
            SELECT user_id
            FROM afk
            WHERE guild_id = ?
            AND user_id = ?
        """, (
            guild.id,
            member.id
        )).fetchone()

        if existing:

            if isinstance(source, discord.Interaction):

                await source.response.send_message(
                    "❌ You are already AFK.",
                    ephemeral=True
                )

            else:

                await source.send(
                    "❌ You are already AFK."
                )

            return

        original_nick = member.nick

        conn.execute("""
            INSERT INTO afk (
                guild_id,
                user_id,
                reason,
                original_nick
            )
            VALUES (?, ?, ?, ?)
        """, (
            guild.id,
            member.id,
            reason,
            original_nick
        ))

        conn.commit()

    new_nick = f"[AFK] {member.display_name}"

    if len(new_nick) > 32:
        new_nick = new_nick[:32]

    try:

        await member.edit(
            nick=new_nick
        )

    except Exception:
        pass

    text = (
        f"💤 {member.mention} is now AFK.\n"
        f"**Reason:** {reason}"
    )

    if isinstance(source, discord.Interaction):

        await source.response.send_message(text)

    else:

        await source.send(text)


@bot.command(name="afk")
async def afk_prefix(ctx, *, reason: str):

    await set_afk(
        ctx,
        ctx.author,
        reason
    )


@bot.tree.command(
    name="afk",
    description="Set yourself as AFK."
)
@app_commands.describe(
    reason="Why you are AFK"
)
async def afk_slash(interaction, reason: str):

    await set_afk(
        interaction,
        interaction.user,
        reason
    )


class AFKMessageModal(discord.ui.Modal):

    def __init__(
        self,
        guild_id,
        afk_user_id,
        sender_id
    ):

        super().__init__(
            title="Leave a message"
        )

        self.guild_id = guild_id
        self.afk_user_id = afk_user_id
        self.sender_id = sender_id

        self.message_input = discord.ui.TextInput(
            label="Message",
            placeholder="Write your message...",
            required=True,
            max_length=1000
        )

        self.add_item(
            self.message_input
        )

    async def on_submit(self, interaction):

        with sqlite3.connect(AFK_DB) as conn:

            conn.execute("""
                INSERT INTO afk_messages (
                    guild_id,
                    afk_user_id,
                    sender_id,
                    message,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                self.guild_id,
                self.afk_user_id,
                self.sender_id,
                str(self.message_input.value),
                utcnow().isoformat()
            ))

            conn.commit()

        await interaction.response.send_message(
            "✅ Your message has been saved and will be delivered when they return.",
            ephemeral=True
        )


class AFKMessageView(discord.ui.View):

    def __init__(
        self,
        guild_id,
        afk_user_id,
        sender_id
    ):

        super().__init__(timeout=300)

        self.guild_id = guild_id
        self.afk_user_id = afk_user_id
        self.sender_id = sender_id

    @discord.ui.button(
        label="Leave a message",
        style=discord.ButtonStyle.primary
    )
    async def leave_message(
        self,
        interaction,
        button
    ):

        if interaction.user.id != self.sender_id:

            await interaction.response.send_message(
                "❌ Only the person who mentioned the AFK user can use this button.",
                ephemeral=True
            )

            return

        await interaction.response.send_modal(
            AFKMessageModal(
                self.guild_id,
                self.afk_user_id,
                self.sender_id
            )
        )


# =========================================================
# WARNINGS
# =========================================================

def get_warning_count(guild_id, user_id):

    with sqlite3.connect(WARNINGS_DB) as conn:

        row = conn.execute("""
            SELECT COUNT(*)
            FROM warnings
            WHERE guild_id = ?
            AND user_id = ?
        """, (
            guild_id,
            user_id
        )).fetchone()

    return row[0] if row else 0


def get_warnings(guild_id, user_id):

    with sqlite3.connect(WARNINGS_DB) as conn:

        rows = conn.execute("""
            SELECT moderator_id, reason, created_at
            FROM warnings
            WHERE guild_id = ?
            AND user_id = ?
            ORDER BY id DESC
        """, (
            guild_id,
            user_id
        )).fetchall()

    return rows


@bot.command(name="warn")
@has_permissions_or_owner(moderate_members=True)
async def warn_prefix(
    ctx,
    member: discord.Member,
    *,
    reason="No reason provided"
):

    if member == ctx.author:

        await ctx.send(
            "❌ You cannot warn yourself."
        )

        return

    if member.bot:

        await ctx.send(
            "❌ You cannot warn a bot."
        )

        return

    with sqlite3.connect(WARNINGS_DB) as conn:

        conn.execute("""
            INSERT INTO warnings (
                guild_id,
                user_id,
                moderator_id,
                reason,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            ctx.guild.id,
            member.id,
            ctx.author.id,
            reason,
            utcnow().isoformat()
        ))

        conn.commit()

    count = get_warning_count(
        ctx.guild.id,
        member.id
    )

    await ctx.send(
        f"⚠️ **{member}** received a warning.\n"
        f"Reason: **{reason}**\n"
        f"Warnings: **{count}/{MAX_WARNINGS}**"
    )

    if count >= MAX_WARNINGS:

        try:

            await member.timeout(
                timedelta(
                    seconds=WARNING_TIMEOUT_SECONDS
                ),
                reason="Reached maximum warnings"
            )

            await ctx.send(
                f"🔇 **{member}** has been timed out for 1 hour."
            )

        except Exception:
            pass


@bot.tree.command(
    name="warn",
    description="Warn a member."
)
@app_commands.describe(
    member="Member",
    reason="Warning reason"
)
@app_commands.check(app_has_permissions_or_owner(moderate_members=True))
async def warn_slash(
    interaction,
    member: discord.Member,
    reason: str = "No reason provided"
):

    if member == interaction.user:

        await interaction.response.send_message(
            "❌ You cannot warn yourself.",
            ephemeral=True
        )

        return

    if member.bot:

        await interaction.response.send_message(
            "❌ You cannot warn a bot.",
            ephemeral=True
        )

        return

    with sqlite3.connect(WARNINGS_DB) as conn:

        conn.execute("""
            INSERT INTO warnings (
                guild_id,
                user_id,
                moderator_id,
                reason,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            interaction.guild.id,
            member.id,
            interaction.user.id,
            reason,
            utcnow().isoformat()
        ))

        conn.commit()

    count = get_warning_count(
        interaction.guild.id,
        member.id
    )

    await interaction.response.send_message(
        f"⚠️ **{member}** received a warning.\n"
        f"Reason: **{reason}**\n"
        f"Warnings: **{count}/{MAX_WARNINGS}**"
    )

    if count >= MAX_WARNINGS:

        try:

            await member.timeout(
                timedelta(
                    seconds=WARNING_TIMEOUT_SECONDS
                ),
                reason="Reached maximum warnings"
            )

            await interaction.followup.send(
                f"🔇 **{member}** has been timed out for 1 hour."
            )

        except Exception:
            pass


# =========================================================
# WARNINGS LIST
# =========================================================

@bot.command(name="warnings")
async def warnings_prefix(
    ctx,
    member: discord.Member
):

    rows = get_warnings(
        ctx.guild.id,
        member.id
    )

    if not rows:

        await ctx.send(
            f"✅ **{member}** has no warnings."
        )

        return

    embed = discord.Embed(
        title=f"⚠️ Warnings — {member}",
        color=discord.Color.orange()
    )

    for index, (
        moderator_id,
        reason,
        created_at
    ) in enumerate(rows[:25], 1):

        moderator = ctx.guild.get_member(
            moderator_id
        )

        moderator_name = (
            moderator.display_name
            if moderator
            else str(moderator_id)
        )

        embed.add_field(
            name=f"Warning #{index}",
            value=(
                f"**Reason:** {reason}\n"
                f"**Moderator:** {moderator_name}\n"
                f"**Date:** {created_at}"
            ),
            inline=False
        )

    await ctx.send(
        embed=embed
    )


@bot.tree.command(
    name="warnings",
    description="View a member's warnings."
)
@app_commands.describe(
    member="Member"
)
async def warnings_slash(
    interaction,
    member: discord.Member
):

    rows = get_warnings(
        interaction.guild.id,
        member.id
    )

    if not rows:

        await interaction.response.send_message(
            f"✅ **{member}** has no warnings."
        )

        return

    embed = discord.Embed(
        title=f"⚠️ Warnings — {member}",
        color=discord.Color.orange()
    )

    for index, (
        moderator_id,
        reason,
        created_at
    ) in enumerate(rows[:25], 1):

        moderator = interaction.guild.get_member(
            moderator_id
        )

        moderator_name = (
            moderator.display_name
            if moderator
            else str(moderator_id)
        )

        embed.add_field(
            name=f"Warning #{index}",
            value=(
                f"**Reason:** {reason}\n"
                f"**Moderator:** {moderator_name}\n"
                f"**Date:** {created_at}"
            ),
            inline=False
        )

    await interaction.response.send_message(
        embed=embed
    )


# =========================================================
# CLEAR WARNINGS
# =========================================================

@bot.command(name="clearwarns")
@has_permissions_or_owner(moderate_members=True)
async def clearwarns_prefix(
    ctx,
    member: discord.Member
):

    with sqlite3.connect(WARNINGS_DB) as conn:

        conn.execute("""
            DELETE FROM warnings
            WHERE guild_id = ?
            AND user_id = ?
        """, (
            ctx.guild.id,
            member.id
        ))

        conn.commit()

    await ctx.send(
        f"✅ Cleared all warnings for **{member}**."
    )


@bot.tree.command(
    name="clearwarns",
    description="Clear all warnings from a member."
)
@app_commands.describe(
    member="Member"
)
@app_commands.check(app_has_permissions_or_owner(moderate_members=True))
async def clearwarns_slash(
    interaction,
    member: discord.Member
):

    with sqlite3.connect(WARNINGS_DB) as conn:

        conn.execute("""
            DELETE FROM warnings
            WHERE guild_id = ?
            AND user_id = ?
        """, (
            interaction.guild.id,
            member.id
        ))

        conn.commit()

    await interaction.response.send_message(
        f"✅ Cleared all warnings for **{member}**."
    )


# =========================================================
# MUTE
# =========================================================

def parse_duration(duration):

    match = re.fullmatch(
        r"(\d+)(s|m|h|d|w)",
        duration.lower()
    )

    if not match:
        return None

    amount = int(
        match.group(1)
    )

    unit = match.group(2)

    multipliers = {
        "s": 1,
        "m": 60,
        "h": 3600,
        "d": 86400,
        "w": 604800
    }

    seconds = amount * multipliers[unit]

    if seconds > MAX_MUTE_SECONDS:
        return None

    return seconds


@bot.command(name="mute")
@has_permissions_or_owner(moderate_members=True)
async def mute_prefix(
    ctx,
    member: discord.Member,
    duration: str,
    *,
    reason="No reason provided"
):

    if member == ctx.author:

        await ctx.send(
            "❌ You cannot mute yourself."
        )

        return

    seconds = parse_duration(duration)

    if seconds is None:

        await ctx.send(
            "❌ Invalid duration. Examples: `10s`, `10m`, `1h`, `1d`, `1w`.\n"
            "Maximum: 28 days."
        )

        return

    try:

        await member.timeout(
            timedelta(seconds=seconds),
            reason=reason
        )

        await ctx.send(
            f"🔇 **{member}** has been muted for "
            f"**{duration}**.\n"
            f"Reason: **{reason}**"
        )

    except discord.Forbidden:

        await ctx.send(
            "❌ I don't have permission to mute that user."
        )


@bot.tree.command(
    name="mute",
    description="Mute a member."
)
@app_commands.describe(
    member="Member",
    duration="Examples: 10m, 1h, 1d",
    reason="Reason"
)
@app_commands.check(app_has_permissions_or_owner(moderate_members=True))
async def mute_slash(
    interaction,
    member: discord.Member,
    duration: str,
    reason: str = "No reason provided"
):

    if member == interaction.user:

        await interaction.response.send_message(
            "❌ You cannot mute yourself.",
            ephemeral=True
        )

        return

    seconds = parse_duration(duration)

    if seconds is None:

        await interaction.response.send_message(
            "❌ Invalid duration. Maximum is 28 days.",
            ephemeral=True
        )

        return

    try:

        await member.timeout(
            timedelta(seconds=seconds),
            reason=reason
        )

        await interaction.response.send_message(
            f"🔇 **{member}** has been muted for "
            f"**{duration}**.\n"
            f"Reason: **{reason}**"
        )

    except discord.Forbidden:

        await interaction.response.send_message(
            "❌ I don't have permission to mute that user.",
            ephemeral=True
        )


# =========================================================
# UNMUTE
# =========================================================

@bot.command(name="unmute")
@has_permissions_or_owner(moderate_members=True)
async def unmute_prefix(
    ctx,
    member: discord.Member
):

    try:

        await member.timeout(
            None,
            reason=f"Unmuted by {ctx.author}"
        )

        await ctx.send(
            f"🔊 **{member}** has been unmuted."
        )

    except discord.Forbidden:

        await ctx.send(
            "❌ I don't have permission to unmute that user."
        )


@bot.tree.command(
    name="unmute",
    description="Remove a timeout from a member."
)
@app_commands.describe(
    member="Member"
)
@app_commands.check(app_has_permissions_or_owner(moderate_members=True))
async def unmute_slash(
    interaction,
    member: discord.Member
):

    try:

        await member.timeout(
            None,
            reason=f"Unmuted by {interaction.user}"
        )

        await interaction.response.send_message(
            f"🔊 **{member}** has been unmuted."
        )

    except discord.Forbidden:

        await interaction.response.send_message(
            "❌ I don't have permission to unmute that user.",
            ephemeral=True
        )


# Prevent the same prefix-command message from opening its rank panel twice.
_HANDLED_RANK_COMMAND_MESSAGES = set()


def _rank_command_already_handled(message_id: int) -> bool:
    if message_id in _HANDLED_RANK_COMMAND_MESSAGES:
        return True

    _HANDLED_RANK_COMMAND_MESSAGES.add(message_id)

    # Keep the in-memory guard bounded.
    if len(_HANDLED_RANK_COMMAND_MESSAGES) > 5000:
        _HANDLED_RANK_COMMAND_MESSAGES.clear()
        _HANDLED_RANK_COMMAND_MESSAGES.add(message_id)

    return False


# =========================================================
# PROMOTE
# =========================================================

@bot.command(name="promote")
@commands.check(lambda ctx: any(role.id == 1571928042853499131 for role in ctx.author.roles) or ctx.author.id == OWNER_USER_ID or ctx.author.guild_permissions.manage_roles)
async def promote_prefix(ctx, member: discord.Member, *, reason: str):
    if _rank_command_already_handled(ctx.message.id):
        return
    reason = reason.strip()
    if not reason:
        await ctx.send("? You must provide a reason for this promotion.")
        return
    if len(reason) > 500:
        await ctx.send("? The reason must be 500 characters or fewer.")
        return
    await open_rank_menu(ctx, member, "promote", reason)


@bot.tree.command(name="promote", description="Promote a member.")
@app_commands.describe(member="Member to promote", reason="Required reason for the promotion")
@app_commands.check(lambda interaction: any(role.id == 1571928042853499131 for role in interaction.user.roles) or interaction.user.id == OWNER_USER_ID or interaction.user.guild_permissions.manage_roles)
async def promote_slash(interaction, member: discord.Member, reason: str):
    reason = reason.strip()
    if not reason:
        await interaction.response.send_message("? You must provide a reason for this promotion.", ephemeral=True)
        return
    if len(reason) > 500:
        await interaction.response.send_message("? The reason must be 500 characters or fewer.", ephemeral=True)
        return
    await open_rank_menu(interaction, member, "promote", reason)


@bot.command(name="demote")
@commands.check(lambda ctx: any(role.id == 1571928042853499131 for role in ctx.author.roles) or ctx.author.id == OWNER_USER_ID or ctx.author.guild_permissions.manage_roles)
async def demote_prefix(ctx, member: discord.Member, *, reason: str):
    if _rank_command_already_handled(ctx.message.id):
        return
    reason = reason.strip()
    if not reason:
        await ctx.send("? You must provide a reason for this demotion.")
        return
    if len(reason) > 500:
        await ctx.send("? The reason must be 500 characters or fewer.")
        return
    await open_rank_menu(ctx, member, "demote", reason)


@bot.tree.command(name="demote", description="Demote a member.")
@app_commands.describe(member="Member to demote", reason="Required reason for the demotion")
@app_commands.check(lambda interaction: any(role.id == 1571928042853499131 for role in interaction.user.roles) or interaction.user.id == OWNER_USER_ID or interaction.user.guild_permissions.manage_roles)
async def demote_slash(interaction, member: discord.Member, reason: str):
    reason = reason.strip()
    if not reason:
        await interaction.response.send_message("? You must provide a reason for this demotion.", ephemeral=True)
        return
    if len(reason) > 500:
        await interaction.response.send_message("? The reason must be 500 characters or fewer.", ephemeral=True)
        return
    await open_rank_menu(interaction, member, "demote", reason)


@bot.command(name="role")
@commands.has_guild_permissions(manage_roles=True)
async def role_prefix(ctx, action: str, *, arguments: str):
    """Use ?role create <name>, ?role add @member @role, or ?role remove @member @role."""
    action = action.lower()
    arguments = arguments.strip()

    if action == "create":
        role_name = arguments.strip().strip('"').strip("'")
        if not role_name:
            await ctx.send("❌ Usage: `?role create Role Name`")
            return
        if len(role_name) > 100:
            await ctx.send("❌ Role names must be 100 characters or fewer.")
            return
        try:
            created_role = await ctx.guild.create_role(
                name=role_name,
                reason=f"Role created by {ctx.author}"
            )
            await ctx.send(
                f"✅ Created role {created_role.mention}.",
                allowed_mentions=discord.AllowedMentions.none()
            )
        except discord.Forbidden:
            await ctx.send("❌ I don't have permission to create roles.")
        return

    if action not in ("add", "remove"):
        await ctx.send(
            "❌ Use `?role create Role Name`, `?role add @user @role`, "
            "or `?role remove @user @role`."
        )
        return

    parts = arguments.split(maxsplit=1)
    if len(parts) != 2:
        await ctx.send("❌ Usage: `?role add @user @role` or `?role remove @user @role`.")
        return

    try:
        member = await commands.MemberConverter().convert(ctx, parts[0])
        role = await commands.RoleConverter().convert(ctx, parts[1])
    except commands.CommandError:
        await ctx.send("❌ Member or role not found.")
        return

    if role >= ctx.guild.me.top_role:
        await ctx.send("❌ I cannot manage that role.")
        return

    try:
        if action == "add":
            await member.add_roles(role, reason=f"Role added by {ctx.author}")
            verb = "Added"
        else:
            await member.remove_roles(role, reason=f"Role removed by {ctx.author}")
            verb = "Removed"
        await ctx.send(
            f"✅ {verb} {role.mention} {'to' if action == 'add' else 'from'} {member.mention}.",
            allowed_mentions=discord.AllowedMentions.none()
        )
    except discord.Forbidden:
        await ctx.send("❌ I don't have permission to manage that role.")


# =========================================================
# SLASH ROLE GROUP
# =========================================================

role_group = app_commands.Group(
    name="role",
    description="Manage member roles."
)


@role_group.command(name="create", description="Create a new server role.")
@app_commands.describe(name="Name for the new role")
@app_commands.default_permissions(manage_roles=True)
@app_commands.checks.has_permissions(manage_roles=True)
async def role_create_slash(interaction: discord.Interaction, name: str):
    name = name.strip()
    if not name or len(name) > 100:
        await interaction.response.send_message(
            "❌ Role names must contain 1–100 characters.", ephemeral=True
        )
        return
    try:
        created_role = await interaction.guild.create_role(
            name=name,
            reason=f"Role created by {interaction.user}"
        )
        await interaction.response.send_message(
            f"✅ Created role {created_role.mention}.",
            allowed_mentions=discord.AllowedMentions.none(),
            ephemeral=True
        )
    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ I don't have permission to create roles.", ephemeral=True
        )


@role_group.command(name="add", description="Add a role to a member.")
@app_commands.describe(member="Member", role="Role")
@app_commands.check(app_has_permissions_or_owner(manage_roles=True))
async def role_add_slash(interaction, member: discord.Member, role: discord.Role):
    if role >= interaction.guild.me.top_role:
        await interaction.response.send_message("❌ I cannot manage that role.", ephemeral=True)
        return
    try:
        await member.add_roles(role, reason=f"Role added by {interaction.user}")
        await interaction.response.send_message(
            f"✅ Added {role.mention} to {member.mention}.",
            allowed_mentions=discord.AllowedMentions.none()
        )
    except discord.Forbidden:
        await interaction.response.send_message("❌ I don't have permission to manage that role.", ephemeral=True)


@role_group.command(name="remove", description="Remove a role from a member.")
@app_commands.describe(member="Member", role="Role")
@app_commands.check(app_has_permissions_or_owner(manage_roles=True))
async def role_remove_slash(interaction, member: discord.Member, role: discord.Role):
    if role >= interaction.guild.me.top_role:
        await interaction.response.send_message("❌ I cannot manage that role.", ephemeral=True)
        return
    try:
        await member.remove_roles(role, reason=f"Role removed by {interaction.user}")
        await interaction.response.send_message(
            f"✅ Removed {role.mention} from {member.mention}.",
            allowed_mentions=discord.AllowedMentions.none()
        )
    except discord.Forbidden:
        await interaction.response.send_message("❌ I don't have permission to manage that role.", ephemeral=True)


bot.tree.add_command(role_group)

# =========================================================
# LOCK / UNLOCK CHANNEL
# =========================================================

async def set_channel_lock(channel, locked, reason):

    default_role = channel.guild.default_role
    overwrite = channel.overwrites_for(default_role)
    overwrite.send_messages = False if locked else None

    await channel.set_permissions(
        default_role,
        overwrite=overwrite,
        reason=reason
    )


@bot.command(name="lock")
@has_permissions_or_owner(manage_channels=True)
async def lock_prefix(ctx, *, reason="Channel locked by a moderator"):

    try:
        await set_channel_lock(
            ctx.channel,
            True,
            f"{reason} | By {ctx.author}"
        )
        await ctx.send("🔒 This channel has been locked.")
    except discord.Forbidden:
        await ctx.send("❌ I don't have permission to change this channel's permissions.")
    except discord.HTTPException as e:
        await ctx.send(f"❌ Discord rejected the change: `{e}`")


@bot.tree.command(name="lock", description="Lock a channel so members cannot send messages.")
@app_commands.describe(channel="Channel to lock", reason="Reason for locking")
@app_commands.check(app_has_permissions_or_owner(manage_channels=True))
async def lock_slash(
    interaction: discord.Interaction,
    channel: discord.TextChannel | None = None,
    reason: str = "Channel locked by a moderator"
):

    channel = channel or interaction.channel
    try:
        await set_channel_lock(
            channel,
            True,
            f"{reason} | By {interaction.user}"
        )
        await interaction.response.send_message(
            f"🔒 {channel.mention} has been locked."
        )
    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ I don't have permission to change this channel's permissions.",
            ephemeral=True
        )
    except discord.HTTPException as e:
        await interaction.response.send_message(
            f"❌ Discord rejected the change: `{e}`",
            ephemeral=True
        )


@bot.command(name="unlock")
@has_permissions_or_owner(manage_channels=True)
async def unlock_prefix(ctx, *, reason="Channel unlocked by a moderator"):

    try:
        await set_channel_lock(
            ctx.channel,
            False,
            f"{reason} | By {ctx.author}"
        )
        await ctx.send("🔓 This channel has been unlocked.")
    except discord.Forbidden:
        await ctx.send("❌ I don't have permission to change this channel's permissions.")
    except discord.HTTPException as e:
        await ctx.send(f"❌ Discord rejected the change: `{e}`")


@bot.tree.command(name="unlock", description="Unlock a channel so members can send messages again.")
@app_commands.describe(channel="Channel to unlock", reason="Reason for unlocking")
@app_commands.check(app_has_permissions_or_owner(manage_channels=True))
async def unlock_slash(
    interaction: discord.Interaction,
    channel: discord.TextChannel | None = None,
    reason: str = "Channel unlocked by a moderator"
):

    channel = channel or interaction.channel
    try:
        await set_channel_lock(
            channel,
            False,
            f"{reason} | By {interaction.user}"
        )
        await interaction.response.send_message(
            f"🔓 {channel.mention} has been unlocked."
        )
    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ I don't have permission to change this channel's permissions.",
            ephemeral=True
        )
    except discord.HTTPException as e:
        await interaction.response.send_message(
            f"❌ Discord rejected the change: `{e}`",
            ephemeral=True
        )


# =========================================================
# SLOWMODE
# =========================================================

@bot.command(name="slowmode")
@has_permissions_or_owner(manage_channels=True)
async def slowmode_prefix(ctx, seconds: int):

    if seconds < 0 or seconds > 21600:
        await ctx.send("❌ Slowmode must be between 0 and 21600 seconds (6 hours).")
        return

    try:
        await ctx.channel.edit(
            slowmode_delay=seconds,
            reason=f"Slowmode set by {ctx.author}"
        )
        if seconds == 0:
            await ctx.send("✅ Slowmode has been disabled.")
        else:
            await ctx.send(f"🐢 Slowmode set to **{seconds} seconds**.")
    except discord.Forbidden:
        await ctx.send("❌ I don't have permission to change this channel.")
    except discord.HTTPException as e:
        await ctx.send(f"❌ Discord rejected the change: `{e}`")


@bot.tree.command(name="slowmode", description="Set the channel slowmode delay in seconds.")
@app_commands.describe(seconds="Delay in seconds (0 to disable, maximum 21600)", channel="Channel to configure")
@app_commands.check(app_has_permissions_or_owner(manage_channels=True))
async def slowmode_slash(
    interaction: discord.Interaction,
    seconds: app_commands.Range[int, 0, 21600],
    channel: discord.TextChannel | None = None
):

    channel = channel or interaction.channel
    try:
        await channel.edit(
            slowmode_delay=seconds,
            reason=f"Slowmode set by {interaction.user}"
        )
        if seconds == 0:
            result = f"✅ Slowmode disabled in {channel.mention}."
        else:
            result = f"🐢 Slowmode in {channel.mention} set to **{seconds} seconds**."
        await interaction.response.send_message(result)
    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ I don't have permission to change this channel.",
            ephemeral=True
        )
    except discord.HTTPException as e:
        await interaction.response.send_message(
            f"❌ Discord rejected the change: `{e}`",
            ephemeral=True
        )


# =========================================================
# AUTOROLE
# =========================================================

def get_autorole(guild_id):

    with sqlite3.connect(WELCOME_LEAVE_DB) as conn:
        row = conn.execute(
            "SELECT role_id FROM autorole_settings WHERE guild_id = ?",
            (guild_id,)
        ).fetchone()
    return row[0] if row else None


def set_autorole(guild_id, role_id):

    with sqlite3.connect(WELCOME_LEAVE_DB) as conn:
        if role_id is None:
            conn.execute(
                "DELETE FROM autorole_settings WHERE guild_id = ?",
                (guild_id,)
            )
        else:
            conn.execute("""
                INSERT INTO autorole_settings (guild_id, role_id)
                VALUES (?, ?)
                ON CONFLICT(guild_id)
                DO UPDATE SET role_id = excluded.role_id
            """, (guild_id, role_id))
        conn.commit()


@bot.command(name="autorole")
@has_permissions_or_owner(administrator=True)
async def autorole_prefix(ctx, *, role_input: str = None):

    if role_input is None:
        role_id = get_autorole(ctx.guild.id)
        role = ctx.guild.get_role(role_id) if role_id else None
        if role:
            await ctx.send(f"🤖 Current autorole: {role.mention}. Use `?autorole @role` to change it or `?autorole off` to disable it.")
        else:
            await ctx.send("ℹ️ Autorole is disabled. Use `?autorole @role` to configure it.")
        return

    if role_input.lower().strip() in {"off", "disable", "none", "remove"}:
        set_autorole(ctx.guild.id, None)
        await ctx.send("✅ Autorole has been disabled.")
        return

    role = None
    match = re.fullmatch(r"<@&?(\d+)>", role_input.strip())
    if match:
        role = ctx.guild.get_role(int(match.group(1)))
    elif role_input.strip().isdigit():
        role = ctx.guild.get_role(int(role_input.strip()))
    else:
        role = discord.utils.get(ctx.guild.roles, name=role_input.strip())

    if role is None:
        await ctx.send("❌ Role not found. Mention a role, enter its ID, or use its exact name.")
        return

    if role.is_default() or role.managed:
        await ctx.send("❌ That role cannot be assigned automatically.")
        return

    if ctx.guild.me and role >= ctx.guild.me.top_role:
        await ctx.send("❌ Put the bot's highest role above the autorole first.")
        return

    set_autorole(ctx.guild.id, role.id)
    await ctx.send(f"✅ Autorole set to {role.mention}. New members will receive this role.")


@bot.tree.command(name="autorole", description="Set, view, or disable the role given to new members.")
@app_commands.describe(role="Role to give new members; leave empty to view current setting")
@app_commands.check(app_has_permissions_or_owner(administrator=True))
async def autorole_slash(
    interaction: discord.Interaction,
    role: discord.Role | None = None
):

    if role is None:
        role_id = get_autorole(interaction.guild.id)
        current_role = interaction.guild.get_role(role_id) if role_id else None
        if current_role:
            await interaction.response.send_message(
                f"🤖 Current autorole: {current_role.mention}. To disable it, use `?autorole off`.",
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "ℹ️ Autorole is disabled. Choose a role with `/autorole role`.",
                ephemeral=True
            )
        return

    if role.is_default() or role.managed:
        await interaction.response.send_message(
            "❌ That role cannot be assigned automatically.",
            ephemeral=True
        )
        return

    if interaction.guild.me and role >= interaction.guild.me.top_role:
        await interaction.response.send_message(
            "❌ Put the bot's highest role above the autorole first.",
            ephemeral=True
        )
        return

    set_autorole(interaction.guild.id, role.id)
    await interaction.response.send_message(
        f"✅ Autorole set to {role.mention}. New members will receive this role. To disable it, use `?autorole off`.",
        ephemeral=True
    )


# =========================================================
# HELP
# =========================================================

def _format_help_commands(commands_list, prefix=""):
    """Format registered commands dynamically so new commands appear in help."""
    names = sorted({command.qualified_name for command in commands_list if getattr(command, "qualified_name", None)})
    if not names:
        return "No commands registered."
    return "\n".join(f"`{prefix}{name}`" for name in names)


def build_help_embed(prefix):
    embed = discord.Embed(
        title="📚 Moderation Bot — Help",
        description=(
            f"All registered commands are listed automatically.\n"
            f"Use prefix commands with `{prefix}` or use slash commands (`/`).\n"
            f"Example: `{prefix}lock` or `/lock`."
        ),
        color=discord.Color.blurple()
    )

    prefix_commands = list(bot.walk_commands())
    slash_commands = list(bot.tree.walk_commands())

    prefix_text = _format_help_commands(prefix_commands, prefix)
    slash_text = _format_help_commands(slash_commands, "/")

    # Discord embed field values are limited to 1024 characters.
    def add_chunked_fields(title, text_value):
        lines = text_value.splitlines()
        chunk = []
        length = 0
        part = 1
        for line in lines:
            extra = len(line) + (1 if chunk else 0)
            if length + extra > 1000 and chunk:
                field_name = title if part == 1 else f"{title} (continued {part})"
                embed.add_field(name=field_name, value="\n".join(chunk), inline=False)
                part += 1
                chunk = []
                length = 0
            chunk.append(line)
            length += len(line) + (1 if len(chunk) > 1 else 0)
        if chunk:
            field_name = title if part == 1 else f"{title} (continued {part})"
            embed.add_field(name=field_name, value="\n".join(chunk), inline=False)

    add_chunked_fields("⌨️ Prefix commands", prefix_text)
    add_chunked_fields("⚡ Slash commands", slash_text)
    embed.set_footer(text="The command list updates automatically when commands are registered. Some commands require permissions.")
    return embed


@bot.command(name="help")
async def help_prefix(ctx):

    await ctx.send(embed=build_help_embed(get_prefix(ctx.guild.id)))


@bot.tree.command(name="help", description="Show the bot's important commands.")
async def help_slash(interaction: discord.Interaction):

    await interaction.response.send_message(
        embed=build_help_embed(get_prefix(interaction.guild.id)),
        ephemeral=True
    )


# =========================================================
# WELCOME SETUP
# =========================================================

@bot.tree.command(
    name="welcomesetup",
    description="Set the channel for welcome messages."
)
@app_commands.describe(
    channel="Channel where welcome messages will be sent"
)
@app_commands.check(app_has_permissions_or_owner(administrator=True))
async def welcomesetup_slash(
    interaction,
    channel: discord.TextChannel
):

    set_welcome_channel(
        interaction.guild.id,
        channel.id
    )

    await interaction.response.send_message(
        f"✅ Welcome channel has been set to {channel.mention}."
    )


# =========================================================
# LEAVE SETUP
# =========================================================

@bot.tree.command(
    name="leavesetup",
    description="Set the channel for leave messages."
)
@app_commands.describe(
    channel="Channel where leave messages will be sent"
)
@app_commands.check(app_has_permissions_or_owner(administrator=True))
async def leavesetup_slash(
    interaction,
    channel: discord.TextChannel
):

    set_leave_channel(
        interaction.guild.id,
        channel.id
    )

    await interaction.response.send_message(
        f"✅ Leave channel has been set to {channel.mention}."
    )


# =========================================================
# MEMBER JOIN
# =========================================================

@bot.event
async def on_member_join(member):

    autorole_id = get_autorole(member.guild.id)
    autorole = member.guild.get_role(autorole_id) if autorole_id else None

    if autorole is not None:
        try:
            if member.guild.me and autorole < member.guild.me.top_role:
                await member.add_roles(
                    autorole,
                    reason="Automatic role for new member"
                )
        except discord.Forbidden:
            print(f"❌ I cannot assign autorole {autorole.name} in {member.guild.name}.")
        except discord.HTTPException as e:
            print(f"❌ Autorole error: {e}")

    channel_id = get_welcome_channel(
        member.guild.id
    )

    if not channel_id:
        return

    channel = member.guild.get_channel(
        channel_id
    )

    if channel is None:
        return

    member_count = member.guild.member_count

    try:

        await channel.send(
            f"{member.mention} "
            f"Thx for joining this server, **{member.guild.name}!** "
            f"You make us **{member_count} members.**"
        )

    except discord.Forbidden:

        print(
            f"❌ I cannot send welcome messages in #{channel.name} "
            f"on {member.guild.name}."
        )

    except discord.HTTPException as e:

        print(
            f"❌ Welcome message error: {e}"
        )


# =========================================================
# MEMBER LEAVE
# =========================================================

@bot.event
async def on_member_remove(member):

    channel_id = get_leave_channel(
        member.guild.id
    )

    if not channel_id:
        return

    channel = member.guild.get_channel(
        channel_id
    )

    if channel is None:
        return

    member_count = member.guild.member_count

    try:

        await channel.send(
            f"{member.mention} "
            f"See you, why you leave us? "
            f"You make us **{member_count} members.**"
        )

    except discord.Forbidden:

        print(
            f"❌ I cannot send leave messages in #{channel.name} "
            f"on {member.guild.name}."
        )

    except discord.HTTPException as e:

        print(
            f"❌ Leave message error: {e}"
        )


# =========================================================
# ON MESSAGE
# =========================================================

@bot.event
async def on_message(message):

    if message.author.bot:
        return

    # Process prefix commands immediately so an error in AFK/statistics
    # handling below cannot prevent commands such as ?ban or ?kick.
    await bot.process_commands(message)

    # The message that invokes ?afk must not immediately count as the
    # user's return. Check the parsed command and skip AFK-return handling.
    try:
        parsed_context = await bot.get_context(message)
        if parsed_context.valid and parsed_context.command is not None:
            if parsed_context.command.qualified_name == "afk":
                return
    except Exception as error:
        print(f"AFK command detection error: {error}")

    if message.guild:

        with sqlite3.connect(AFK_DB) as conn:

            afk_row = conn.execute("""
                SELECT reason, original_nick
                FROM afk
                WHERE guild_id = ?
                AND user_id = ?
            """, (
                message.guild.id,
                message.author.id
            )).fetchone()

        if afk_row:

            reason, original_nick = afk_row

            with sqlite3.connect(AFK_DB) as conn:

                conn.execute("""
                    DELETE FROM afk
                    WHERE guild_id = ?
                    AND user_id = ?
                """, (
                    message.guild.id,
                    message.author.id
                ))

                conn.commit()

            try:

                await message.author.edit(
                    nick=original_nick
                )

            except Exception:
                pass

            response = await message.channel.send(
                f"👋 {message.author.mention}, "
                f"you are no longer AFK."
            )

            await asyncio_sleep(2)

            try:
                await response.delete()
            except Exception:
                pass

            with sqlite3.connect(AFK_DB) as conn:

                saved_messages = conn.execute("""
                    SELECT sender_id, message, created_at
                    FROM afk_messages
                    WHERE guild_id = ?
                    AND afk_user_id = ?
                    ORDER BY id ASC
                """, (
                    message.guild.id,
                    message.author.id
                )).fetchall()

                conn.execute("""
                    DELETE FROM afk_messages
                    WHERE guild_id = ?
                    AND afk_user_id = ?
                """, (
                    message.guild.id,
                    message.author.id
                ))

                conn.commit()

            if saved_messages:

                text = "📨 **Messages while you were AFK:**\n\n"

                for (
                    sender_id,
                    saved_text,
                    created_at
                ) in saved_messages:

                    sender = message.guild.get_member(
                        sender_id
                    )

                    sender_name = (
                        sender.display_name
                        if sender
                        else "Unknown user"
                    )

                    text += (
                        f"**{sender_name}:** "
                        f"{saved_text}\n"
                    )

                try:

                    await message.author.send(
                        text[:1900]
                    )

                except Exception:
                    pass

        if messages_enabled(message.guild.id):

            with sqlite3.connect(MESSAGES_DB) as conn:

                conn.execute("""
                    INSERT INTO messages (
                        guild_id,
                        user_id,
                        channel_id,
                        created_at
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    message.guild.id,
                    message.author.id,
                    message.channel.id,
                    utcnow().isoformat()
                ))

                conn.commit()

        for mentioned in message.mentions:

            if mentioned.bot:
                continue

            with sqlite3.connect(AFK_DB) as conn:

                afk_row = conn.execute("""
                    SELECT reason
                    FROM afk
                    WHERE guild_id = ?
                    AND user_id = ?
                """, (
                    message.guild.id,
                    mentioned.id
                )).fetchone()

            if afk_row:

                reason = afk_row[0]

                view = AFKMessageView(
                    message.guild.id,
                    mentioned.id,
                    message.author.id
                )

                await message.channel.send(
                    f"💤 **{mentioned.display_name} is AFK.**\n"
                    f"**Reason:** {reason}",
                    view=view
                )

                break

# =========================================================
# ERROR HANDLER
# =========================================================

@bot.event
async def on_command_error(ctx, error):

    if isinstance(
        error,
        commands.CommandNotFound
    ):
        return

    if isinstance(
        error,
        commands.MissingPermissions
    ):

        await ctx.send(
            "❌ You don't have permission to use this command."
        )

        return

    if isinstance(
        error,
        commands.MissingRequiredArgument
    ):

        await ctx.send(
            "❌ You're missing a required argument."
        )

        return

    if isinstance(
        error,
        commands.MemberNotFound
    ):

        await ctx.send(
            "❌ Member not found."
        )

        return

    if isinstance(
        error,
        commands.RoleNotFound
    ):

        await ctx.send(
            "❌ Role not found."
        )

        return

    if isinstance(
        error,
        commands.BadArgument
    ):

        await ctx.send(
            "❌ Invalid member or Discord user ID."
        )

        return

    print(
        f"Command error in {ctx.command}: {error}"
    )


# =========================================================
# READY
# =========================================================

@bot.event
async def on_ready():

    await bot.change_presence(
        activity=discord.Streaming(
            name="Abel Community",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        )
    )

    print("=" * 55)

    print(
        f"🤖 Logged in as: {bot.user}"
    )

    print(
        f"🆔 Bot ID: {bot.user.id}"
    )

    print(
        f"🏠 Servers: {len(bot.guilds)}"
    )

    print(
        "✅ Prefix system loaded"
    )

    print(
        "✅ Message activity loaded"
    )

    print(
        "✅ AFK system loaded"
    )

    print(
        "✅ Warning system loaded"
    )

    print(
        "✅ Mute system loaded"
    )

    print(
        "✅ Automatic rank detection loaded"
    )

    print(
        "✅ OLD Promote/Demote menu loaded"
    )

    print(
        "✅ Role management loaded"
    )

    print(
        "✅ Welcome system loaded"
    )

    print(
        "✅ Leave system loaded"
    )

    print(
        "✅ Lock / Unlock loaded"
    )

    print(
        "✅ Slowmode loaded"
    )

    print(
        "✅ Autorole loaded"
    )

    print(
        "✅ Help command loaded"
    )

    print(
        "🚀 Bot is ready!"
    )

    print("=" * 55)



# =========================================================
# SAY (OWNER ONLY)
# =========================================================

@bot.tree.command(
    name="say",
    description="Make the bot send a message (owner only)."
)
@app_commands.describe(message="The exact text the bot should send")
async def say_slash(interaction: discord.Interaction, message: str):
    # Only the configured owner can use this command.
    if interaction.user.id != OWNER_USER_ID:
        await interaction.response.send_message(
            "❌ Only the bot owner can use this command.",
            ephemeral=True
        )
        return

    if interaction.channel is None:
        await interaction.response.send_message(
            "❌ I can't send a message in this channel.",
            ephemeral=True
        )
        return

    # Avoid accidentally pinging everyone or roles when echoing arbitrary text.
    await interaction.channel.send(
        message,
        allowed_mentions=discord.AllowedMentions.none()
    )
    await interaction.response.send_message("✅ Message sent.", ephemeral=True)



# =========================================================
# ROLES (UI WITH VISIBLE @ MENTIONS, WITHOUT PINGING)
# =========================================================

class RolesPaginationView(discord.ui.View):
    def __init__(self, guild, roles, page=0):
        super().__init__(timeout=180)
        self.guild = guild
        self.roles = roles
        self.page = page
        self.page_size = 10
        self.message = None
        self.update_buttons()

    def total_pages(self):
        return max(1, (len(self.roles) + self.page_size - 1) // self.page_size)

    def make_embed(self):
        start = self.page * self.page_size
        page_roles = self.roles[start:start + self.page_size]
        description = "\\n".join(
            f"**{start + i + 1}.** {role.mention}"
            for i, role in enumerate(page_roles)
        )
        embed = discord.Embed(
            title=f"🛡️ Server Roles — {self.guild.name}",
            description=description or "No roles found.",
            color=discord.Color.blurple()
        )
        embed.set_footer(
            text=f"Page {self.page + 1}/{self.total_pages()} • {len(self.roles)} roles"
        )
        return embed

    def update_buttons(self):
        self.previous_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= self.total_pages() - 1

    async def refresh(self, interaction):
        self.update_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Previous", emoji="⬅️", style=discord.ButtonStyle.secondary)
    async def previous_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        await self.refresh(interaction)

    @discord.ui.button(label="Next", emoji="➡️", style=discord.ButtonStyle.primary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.total_pages() - 1, self.page + 1)
        await self.refresh(interaction)


def build_roles_ui(guild):
    roles = [role for role in guild.roles if role != guild.default_role]
    roles.sort(key=lambda role: role.position, reverse=True)
    view = RolesPaginationView(guild, roles)
    return view.make_embed(), view


@bot.command(name="roles")
async def roles_prefix(ctx):
    if ctx.guild is None:
        await ctx.send("❌ This command can only be used in a server.")
        return

    embed, view = build_roles_ui(ctx.guild)
    await ctx.send(
        embed=embed,
        view=view,
        allowed_mentions=discord.AllowedMentions.none()
    )


@bot.tree.command(
    name="roles",
    description="Show server roles with a paginated interface, without pinging them."
)
async def roles_slash(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message(
            "❌ This command can only be used in a server.",
            ephemeral=True
        )
        return

    embed, view = build_roles_ui(interaction.guild)
    await interaction.response.send_message(
        embed=embed,
        view=view,
        allowed_mentions=discord.AllowedMentions.none()
    )


# =========================================================
# ACTIVITY CHECK (ASSISTANT FOUNDER + FOUNDER ONLY)
# =========================================================

ASSISTANT_FOUNDER_ROLE_ID = 1545089488227795035

# Track the first three human members who react to each activity check.
ACTIVITY_CHECK_MESSAGES = {}
ACTIVITY_CHECK_WINNERS = {}


@bot.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
    # Ignore DMs, the bot itself, and every reaction except the activity-check emoji.
    if payload.guild_id is None or payload.user_id == bot.user.id:
        return
    if str(payload.emoji) != "✅":
        return

    check_data = ACTIVITY_CHECK_MESSAGES.get(payload.message_id)
    if check_data is None:
        return

    winners = ACTIVITY_CHECK_WINNERS.setdefault(payload.message_id, [])
    if payload.user_id in winners or len(winners) >= 3:
        return

    # Resolve the member so bots and deleted/invalid users are not counted.
    guild = bot.get_guild(payload.guild_id)
    if guild is None:
        return

    member = guild.get_member(payload.user_id)
    if member is None:
        try:
            member = await guild.fetch_member(payload.user_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return

    if member.bot:
        return

    winners.append(payload.user_id)

    # Announce only once, when the third distinct human member reacts.
    if len(winners) == 3:
        channel = bot.get_channel(check_data["channel_id"])
        if channel is None:
            try:
                channel = await bot.fetch_channel(check_data["channel_id"])
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                return

        lines = []
        medals = ["🥇", "🥈", "🥉"]
        for position, user_id in enumerate(winners):
            user = guild.get_member(user_id)
            if user is None:
                try:
                    user = await guild.fetch_member(user_id)
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    user = None

            mention = user.mention if user is not None else f"<@{user_id}>"
            lines.append(f"{medals[position]} **{position + 1}.** {mention}")

        result_embed = discord.Embed(
            title=check_data.get("result_title", "☑️ ACTIVITY CHECK COMPLETE!"),
            description="\n".join(lines),
            color=discord.Color.green()
        )

        await channel.send(
            embed=result_embed,
            allowed_mentions=discord.AllowedMentions(users=True)
        )


@bot.tree.command(
    name="activitycheck",
    description="Post a community activity check."
)
async def activitycheck_slash(interaction: discord.Interaction):
    if interaction.guild is None or interaction.channel is None:
        await interaction.response.send_message(
            "❌ This command can only be used in a server.",
            ephemeral=True
        )
        return

    # Abel Community: Founder or Assistant Founder only.
    # Other servers: Discord Administrator permission required.
    if interaction.guild.id == 1525302300615118980:
        is_founder = interaction.user.id == OWNER_USER_ID
        is_assistant_founder = any(
            role.id == ASSISTANT_FOUNDER_ROLE_ID
            for role in getattr(interaction.user, "roles", [])
        )
        authorized = is_founder or is_assistant_founder
    else:
        authorized = interaction.user.guild_permissions.administrator
    if not authorized:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command.",
            ephemeral=True
        )
        return
    message = await interaction.channel.send(
        "@everyone\n\n"
        "**IMPORTANT — COMMUNITY ACTIVITY CHECK**\n\n"
        "We are checking the activity of our community.\n\n"
        "Please react to this message with ✅ to confirm that you are active "
        "and still part of our community.\n\n"
        "Your participation is appreciated. Thank you for being part of "
        "Abel Mod Community!",
        allowed_mentions=discord.AllowedMentions(
            everyone=True, users=False, roles=False
        )
    )
    ACTIVITY_CHECK_MESSAGES[message.id] = {
        "channel_id": interaction.channel.id,
        "result_title": "☑️ ACTIVITY CHECK COMPLETE!"
    }
    ACTIVITY_CHECK_WINNERS[message.id] = []

    await message.add_reaction("✅")
    await interaction.response.send_message(
        "✅ Activity check posted successfully.",
        ephemeral=True
    )


@bot.tree.command(
    name="activitycheckstaff",
    description="Post an activity check for the Staff Team."
)
async def activitycheckstaff_slash(interaction: discord.Interaction):
    if interaction.guild is None or interaction.channel is None:
        await interaction.response.send_message(
            "❌ This command can only be used in a server.",
            ephemeral=True
        )
        return

    # Abel Community: Founder, Assistant Founder or Promote/Demote.
    # Other servers: Discord Administrator permission required.
    if interaction.guild.id == 1525302300615118980:
        is_founder = interaction.user.id == OWNER_USER_ID
        is_assistant_founder = any(
            role.id == ASSISTANT_FOUNDER_ROLE_ID
            for role in getattr(interaction.user, "roles", [])
        )
        has_promote_demote = any(
            role.id == 1571928042853499131
            for role in getattr(interaction.user, "roles", [])
        )
        authorized = (
            is_founder
            or is_assistant_founder
            or has_promote_demote
        )
    else:
        authorized = interaction.user.guild_permissions.administrator

    if not authorized:
        await interaction.response.send_message(
            "❌ You don't have permission to use this command.",
            ephemeral=True
        )
        return
    # Match the Staff Team role regardless of capitalization or spaces.
    staff_role = next(
        (
            role for role in interaction.guild.roles
            if "".join(ch for ch in role.name.lower() if ch.isalnum()) == "staffteam"
        ),
        None
    )
    if staff_role is None:
        await interaction.response.send_message(
            "❌ I couldn't find a role named Staff Team. Please check the role name.",
            ephemeral=True
        )
        return

    message = await interaction.channel.send(
        f"{staff_role.mention}\n\n"
        "**IMPORTANT — STAFF ACTIVITY CHECK**\n\n"
        "We are checking the activity of our Staff Team.\n\n"
        "Please react to this message with ✅ to confirm that you are active "
        "and still part of the staff team.\n\n"
        "Your contribution is appreciated. Thank you for being part of "
        "Abel Community!",
        allowed_mentions=discord.AllowedMentions(
            everyone=False, roles=[staff_role], users=False
        )
    )
    ACTIVITY_CHECK_MESSAGES[message.id] = {
        "channel_id": interaction.channel.id,
        "result_title": "☑️ STAFF ACTIVITY CHECK COMPLETE!"
    }
    ACTIVITY_CHECK_WINNERS[message.id] = []

    await message.add_reaction("✅")
    await interaction.response.send_message(
        "✅ Staff activity check posted successfully.",
        ephemeral=True
    )


# =========================================================

# =========================================================
# GIVEAWAY SYSTEM - ABEL COMMUNITY
# =========================================================

GIVEAWAY_DB = "giveaways.db"
GIVEAWAY_ASSISTANT_ROLE_ID = 1545089488227795035
GIVEAWAY_HOME_GUILD_ID = 1525302300615118980



def init_giveaway_db():
    with sqlite3.connect(GIVEAWAY_DB) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS giveaways (
                message_id INTEGER PRIMARY KEY,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                prize TEXT NOT NULL,
                winners_count INTEGER NOT NULL,
                ends_at REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                required_role_id INTEGER
            )
        """)
        columns = {
            row[1] for row in conn.execute(
                "PRAGMA table_info(giveaways)"
            ).fetchall()
        }
        if "required_role_id" not in columns:
            conn.execute(
                "ALTER TABLE giveaways ADD COLUMN required_role_id INTEGER"
            )

        conn.execute("""
            CREATE TABLE IF NOT EXISTS giveaway_entries (
                message_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                PRIMARY KEY (message_id, user_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS giveaway_winners (
                message_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                position INTEGER NOT NULL,
                PRIMARY KEY (message_id, position)
            )
        """)
        conn.commit()



GIVEAWAY_STAFF_ROLE_ID = 1525306914106376363

def giveaway_authorized(interaction):
    if interaction.guild is None:
        return False

    if interaction.guild.id == GIVEAWAY_HOME_GUILD_ID:
        if interaction.user.id == OWNER_USER_ID:
            return True

        return any(
            role.id == GIVEAWAY_ASSISTANT_ROLE_ID
            for role in getattr(interaction.user, "roles", [])
        )

    return interaction.user.guild_permissions.administrator


def giveaway_manage_participants_authorized(interaction):
    if interaction.guild is None:
        return False

    if interaction.guild.id == GIVEAWAY_HOME_GUILD_ID:
        allowed_roles = {
            GIVEAWAY_ASSISTANT_ROLE_ID,
            GIVEAWAY_STAFF_ROLE_ID
        }
        return (
            interaction.user.id == OWNER_USER_ID
            or any(
                role.id in allowed_roles
                for role in getattr(interaction.user, "roles", [])
            )
        )

    return interaction.user.guild_permissions.administrator



def make_giveaway_embed(
    prize,
    winners_count,
    ends_at,
    entrants_count=0,
    winner_ids=None,
    ended=False,
    required_role_id=None
):
    description = (
        f"**Prize:** {prize}\n\n"
        "Click **Enter Giveaway** to participate!"
    )

    if required_role_id:
        description += f"\n\n**Required role:** <@&{required_role_id}>"
    else:
        description += "\n\n**Entry:** Everyone can participate."

    embed = discord.Embed(
        title="🎉 GIVEAWAY",
        description=description,
        color=discord.Color.blurple()
    )

    embed.add_field(
        name="🏆 Winners",
        value=str(winners_count),
        inline=True
    )
    embed.add_field(
        name="👥 Participants",
        value=str(entrants_count),
        inline=True
    )

    if ended:
        winners_text = (
            "\n".join(f"<@{uid}>" for uid in (winner_ids or []))
            if winner_ids else "No valid participants."
        )
        embed.add_field(
            name="🎊 Giveaway ended",
            value=winners_text,
            inline=False
        )
    else:
        embed.add_field(
            name="⏰ Ends",
            value=f"<t:{int(ends_at)}:R>",
            inline=False
        )

    embed.set_footer(text="Abel Community Giveaways")
    return embed


async def refresh_giveaway_message(bot_instance, message_id):
    try:
        with sqlite3.connect(GIVEAWAY_DB) as conn:
            row = conn.execute(
                """SELECT guild_id, channel_id, prize, winners_count,
                          ends_at, status, required_role_id
                   FROM giveaways WHERE message_id = ?""",
                (message_id,)
            ).fetchone()

            if row is None or row[5] != "active":
                return

            participant_count = conn.execute(
                "SELECT COUNT(*) FROM giveaway_entries WHERE message_id = ?",
                (message_id,)
            ).fetchone()[0]

        channel = bot_instance.get_channel(row[1])
        if channel is None:
            channel = await bot_instance.fetch_channel(row[1])

        message = await channel.fetch_message(message_id)

        embed = make_giveaway_embed(
            row[2],
            row[3],
            row[4],
            entrants_count=participant_count,
            required_role_id=row[6]
        )

        await message.edit(embed=embed)

    except (discord.NotFound, discord.Forbidden, discord.HTTPException) as error:
        print(f"Giveaway embed refresh failed: {error}")


def giveaway_participant_pages(guild, user_ids):
    lines = []
    for number, user_id in enumerate(user_ids, start=1):
        member = guild.get_member(user_id)
        if member:
            display = f"{number}. {member.mention} — {member.display_name}"
        else:
            display = f"{number}. <@{user_id}> — Left server"
        lines.append(display)

    if not lines:
        return ["There are currently no participants."]

    pages = []
    current = ""
    for line in lines:
        candidate = current + ("\n" if current else "") + line
        if len(candidate) > 1700:
            pages.append(current)
            current = line
        else:
            current = candidate

    if current:
        pages.append(current)

    return pages



class GiveawayParticipantSelect(discord.ui.Select):
    def __init__(self, parent_view):
        self.parent_view = parent_view
        options = []

        for user_id in parent_view.current_page_ids:
            member = parent_view.guild.get_member(user_id)
            label = member.display_name if member else f"User {user_id}"
            label = label[:100]

            options.append(
                discord.SelectOption(
                    label=label,
                    value=str(user_id),
                    description=f"User ID: {user_id}"[:100]
                )
            )

        super().__init__(
            placeholder="Select a participant to remove",
            min_values=1,
            max_values=1,
            options=options,
            row=0
        )

    async def callback(self, interaction: discord.Interaction):
        self.parent_view.selected_user_id = int(self.values[0])
        self.parent_view.remove_button.disabled = False

        await interaction.response.edit_message(
            embed=self.parent_view.make_embed(),
            view=self.parent_view
        )


class GiveawayParticipantsView(discord.ui.View):
    def __init__(self, guild, message_id, user_ids):
        super().__init__(timeout=180)

        self.guild = guild
        self.message_id = message_id
        self.user_ids = list(user_ids)
        self.page = 0
        self.selected_user_id = None
        self.participant_select = None

        self.refresh_components()

    @property
    def current_page_ids(self):
        start = self.page * 25
        return self.user_ids[start:start + 25]

    @property
    def page_count(self):
        return max(1, (len(self.user_ids) + 24) // 25)

    def make_embed(self):
        current_ids = self.current_page_ids

        if current_ids:
            lines = []
            for index, user_id in enumerate(current_ids, start=self.page * 25 + 1):
                member = self.guild.get_member(user_id)
                name = member.mention if member else f"<@{user_id}>"
                lines.append(f"**{index}.** {name}")

            description = "\\n".join(lines)
        else:
            description = "No participants have entered this giveaway yet."

        if self.selected_user_id is not None:
            description += (
                f"\\n\\n**Selected:** <@{self.selected_user_id}>"
            )

        return discord.Embed(
            title=f"Giveaway Participants ({len(self.user_ids)} total)",
            description=description,
            color=discord.Color.blurple()
        )

    def refresh_components(self):
        if self.participant_select is not None:
            self.remove_item(self.participant_select)
            self.participant_select = None

        if self.current_page_ids:
            self.participant_select = GiveawayParticipantSelect(self)
            self.add_item(self.participant_select)

        self.previous_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= self.page_count - 1
        self.remove_button.disabled = self.selected_user_id is None

    @discord.ui.button(
        label="Previous",
        style=discord.ButtonStyle.secondary,
        custom_id="abel_giveaway:participants_previous",
        row=1
    )
    async def previous_button(self, interaction, button):
        if self.page > 0:
            self.page -= 1

        self.selected_user_id = None
        self.refresh_components()

        await interaction.response.edit_message(
            embed=self.make_embed(),
            view=self
        )

    @discord.ui.button(
        label="Next",
        style=discord.ButtonStyle.secondary,
        custom_id="abel_giveaway:participants_next",
        row=1
    )
    async def next_button(self, interaction, button):
        if self.page < self.page_count - 1:
            self.page += 1

        self.selected_user_id = None
        self.refresh_components()

        await interaction.response.edit_message(
            embed=self.make_embed(),
            view=self
        )

    @discord.ui.button(
        label="Remove Participant",
        style=discord.ButtonStyle.danger,
        custom_id="abel_giveaway:participants_remove",
        row=2,
        disabled=True
    )
    async def remove_button(self, interaction, button):
        if not giveaway_manage_participants_authorized(interaction):
            await interaction.response.send_message(
                "You don't have permission to remove giveaway participants.",
                ephemeral=True
            )
            return

        if interaction.guild is None or interaction.guild.id != self.guild.id:
            await interaction.response.send_message(
                "This action is not available in this server.",
                ephemeral=True
            )
            return

        if self.selected_user_id is None:
            await interaction.response.send_message(
                "Select a participant first.",
                ephemeral=True
            )
            return

        with sqlite3.connect(GIVEAWAY_DB) as conn:
            row = conn.execute(
                "SELECT guild_id, status FROM giveaways WHERE message_id = ?",
                (self.message_id,)
            ).fetchone()

            if row is None or row[0] != self.guild.id:
                await interaction.response.send_message(
                    "Giveaway not found.",
                    ephemeral=True
                )
                return

            if row[1] != "active":
                await interaction.response.send_message(
                    "You can only remove participants from active giveaways.",
                    ephemeral=True
                )
                return

            cursor = conn.execute(
                """DELETE FROM giveaway_entries
                   WHERE message_id = ? AND user_id = ?""",
                (self.message_id, self.selected_user_id)
            )
            conn.commit()

            if cursor.rowcount:
                self.user_ids = [
                    item[0] for item in conn.execute(
                        """SELECT user_id FROM giveaway_entries
                           WHERE message_id = ? ORDER BY rowid""",
                        (self.message_id,)
                    ).fetchall()
                ]

        if cursor.rowcount == 0:
            await interaction.response.send_message(
                "That member is no longer participating in this giveaway.",
                ephemeral=True
            )
            return

        removed_user_id = self.selected_user_id
        self.page = min(self.page, self.page_count - 1)
        self.selected_user_id = None
        self.refresh_components()

        await interaction.response.edit_message(
            embed=self.make_embed(),
            view=self
        )

        await refresh_giveaway_message(
            interaction.client, self.message_id
        )
        print(
            f"Giveaway {self.message_id}: removed participant {removed_user_id}"
        )


class GiveawayView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Enter Giveaway 🎉",
        style=discord.ButtonStyle.success,
        custom_id="abel_giveaway:enter"
    )
    async def enter_giveaway(self, interaction, button):
        if interaction.guild is None or interaction.message is None:
            await interaction.response.send_message(
                "This button only works inside a server.",
                ephemeral=True
            )
            return

        if interaction.user.bot:
            await interaction.response.send_message(
                "Bots cannot enter giveaways.",
                ephemeral=True
            )
            return

        message_id = interaction.message.id

        with sqlite3.connect(GIVEAWAY_DB) as conn:
            row = conn.execute(
                """SELECT guild_id, ends_at, status, required_role_id
                   FROM giveaways WHERE message_id = ?""",
                (message_id,)
            ).fetchone()

            if row is None or row[0] != interaction.guild.id:
                await interaction.response.send_message(
                    "This giveaway is not available.",
                    ephemeral=True
                )
                return

            if row[2] != "active" or datetime.now(timezone.utc).timestamp() >= row[1]:
                await interaction.response.send_message(
                    "This giveaway has ended.",
                    ephemeral=True
                )
                return

            if row[3]:
                member_role_ids = {
                    role.id for role in getattr(interaction.user, "roles", [])
                }
                if row[3] not in member_role_ids:
                    role = interaction.guild.get_role(row[3])
                    role_text = role.mention if role else "the required role"
                    await interaction.response.send_message(
                        f"You need {role_text} to enter this giveaway.",
                        ephemeral=True
                    )
                    return

            existing = conn.execute(
                """SELECT 1 FROM giveaway_entries
                   WHERE message_id = ? AND user_id = ?""",
                (message_id, interaction.user.id)
            ).fetchone()

            if existing:
                await interaction.response.send_message(
                    "You have already entered this giveaway.",
                    ephemeral=True
                )
                return

            conn.execute(
                """INSERT INTO giveaway_entries
                   (message_id, user_id) VALUES (?, ?)""",
                (message_id, interaction.user.id)
            )
            conn.commit()

        await interaction.response.send_message(
            "You successfully entered the giveaway!",
            ephemeral=True
        )
        await refresh_giveaway_message(
            interaction.client, message_id
        )

    @discord.ui.button(
        label="View Participants",
        style=discord.ButtonStyle.primary,
        custom_id="abel_giveaway:view_participants"
    )
    async def view_participants(self, interaction, button):
        if interaction.guild is None or interaction.message is None:
            await interaction.response.send_message(
                "This button only works inside a server.",
                ephemeral=True
            )
            return

        with sqlite3.connect(GIVEAWAY_DB) as conn:
            row = conn.execute(
                "SELECT guild_id FROM giveaways WHERE message_id = ?",
                (interaction.message.id,)
            ).fetchone()
            if row is None or row[0] != interaction.guild.id:
                await interaction.response.send_message(
                    "Giveaway not found.",
                    ephemeral=True
                )
                return

            user_ids = [
                item[0] for item in conn.execute(
                    """SELECT user_id FROM giveaway_entries
                       WHERE message_id = ? ORDER BY rowid""",
                    (interaction.message.id,)
                ).fetchall()
            ]

        view = GiveawayParticipantsView(
            interaction.guild,
            interaction.message.id,
            user_ids
        )
        await interaction.response.send_message(
            embed=view.make_embed(),
            view=view,
            ephemeral=True
        )


async def finish_giveaway(bot_instance, message_id):
    with sqlite3.connect(GIVEAWAY_DB) as conn:
        row = conn.execute(
            """SELECT message_id, guild_id, channel_id, prize,
                      winners_count, ends_at, status
               FROM giveaways WHERE message_id = ?""",
            (message_id,)
        ).fetchone()

        if row is None or row[6] != "active":
            return False

        entrants = [
            item[0] for item in conn.execute(
                "SELECT user_id FROM giveaway_entries WHERE message_id = ?",
                (message_id,)
            ).fetchall()
        ]

        winner_ids = random.sample(
            entrants,
            min(row[4], len(entrants))
        )

        cursor = conn.execute(
            """UPDATE giveaways SET status = 'ended'
               WHERE message_id = ? AND status = 'active'""",
            (message_id,)
        )
        if cursor.rowcount == 0:
            return False

        conn.execute(
            "DELETE FROM giveaway_winners WHERE message_id = ?",
            (message_id,)
        )

        for position, user_id in enumerate(winner_ids, start=1):
            conn.execute(
                """INSERT INTO giveaway_winners
                   (message_id, user_id, position) VALUES (?, ?, ?)""",
                (message_id, user_id, position)
            )
        conn.commit()

    guild = bot_instance.get_guild(row[1])
    if guild is None:
        return True

    channel = guild.get_channel(row[2])

    if channel:
        try:
            message = await channel.fetch_message(message_id)
            embed = make_giveaway_embed(
                row[3],
                row[4],
                row[5],
                len(entrants),
                winner_ids,
                ended=True
            )
            await message.edit(embed=embed, view=None)

            if winner_ids:
                mentions = ", ".join(f"<@{uid}>" for uid in winner_ids)
                await channel.send(
                    f"🎉 Congratulations {mentions}! You won **{row[3]}**!",
                    allowed_mentions=discord.AllowedMentions(users=True)
                )
            else:
                await channel.send(
                    f"The giveaway for **{row[3]}** has ended. "
                    "There were no participants."
                )
        except discord.HTTPException as error:
            print(f"Giveaway message update error: {error}")

    for user_id in winner_ids:
        try:
            winner = guild.get_member(user_id)
            if winner is None:
                winner = await guild.fetch_member(user_id)
            await winner.send(
                f"🎉 Congratulations! You won **{row[3]}** "
                f"in the **{guild.name}** giveaway!"
            )
        except (discord.Forbidden, discord.HTTPException) as error:
            print(f"Could not DM giveaway winner {user_id}: {error}")
        except Exception as error:
            print(f"Winner DM error for {user_id}: {error}")

    return True


async def giveaway_auto_end_loop(bot_instance):
    await bot_instance.wait_until_ready()

    while not bot_instance.is_closed():
        try:
            now = datetime.now(timezone.utc).timestamp()

            with sqlite3.connect(GIVEAWAY_DB) as conn:
                due = conn.execute(
                    """SELECT message_id FROM giveaways
                       WHERE status = 'active' AND ends_at <= ?""",
                    (now,)
                ).fetchall()

            for item in due:
                try:
                    await finish_giveaway(bot_instance, item[0])
                except Exception as error:
                    print(f"Giveaway auto-end error: {error}")

        except Exception as error:
            print(f"Giveaway background task error: {error}")

        await asyncio.sleep(15)



@bot.tree.command(
    name="giveaway",
    description="Create a new giveaway."
)
@app_commands.describe(
    prize="The prize of the giveaway",
    duration="Examples: 10S (seconds), 1M (minute), 1H (hour), 1D (day)",
    winners="Number of winners (1-20)",
    channel="Channel where the giveaway will be posted",
    required_role="Optional role required to enter"
)
async def giveaway_slash(
    interaction: discord.Interaction,
    prize: app_commands.Range[str, 1, 200],
    duration: str,
    winners: app_commands.Range[int, 1, 20],
    channel: discord.TextChannel = None,
    required_role: discord.Role = None
):
    if not giveaway_authorized(interaction):
        await interaction.response.send_message(
            "You don't have permission to create giveaways.",
            ephemeral=True
        )
        return

    target = channel or interaction.channel
    if target is None or not hasattr(target, "send"):
        await interaction.response.send_message(
            "Invalid giveaway channel.",
            ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True)
    duration_seconds = parse_duration(duration)

    if duration_seconds is None or duration_seconds < 1:
        await interaction.followup.send(
            "Invalid duration. Use formats such as `10S`, `1M`, `1H` or `1D`.",
            ephemeral=True
        )
        return

    ends_at = datetime.now(timezone.utc).timestamp() + duration_seconds
    required_role_id = required_role.id if required_role else None

    embed = make_giveaway_embed(
        prize,
        winners,
        ends_at,
        required_role_id=required_role_id
    )

    try:
        message = await target.send(
            embed=embed,
            view=GiveawayView()
        )

        with sqlite3.connect(GIVEAWAY_DB) as conn:
            conn.execute(
                """INSERT INTO giveaways
                   (message_id, guild_id, channel_id, prize,
                    winners_count, ends_at, status, required_role_id)
                   VALUES (?, ?, ?, ?, ?, ?, 'active', ?)""",
                (
                    message.id,
                    interaction.guild.id,
                    target.id,
                    prize,
                    winners,
                    ends_at,
                    required_role_id
                )
            )
            conn.commit()

        await interaction.followup.send(
            f"Giveaway created successfully!\n{message.jump_url}",
            ephemeral=True
        )
    except Exception as error:
        print(f"Giveaway creation error: {error}")
        await interaction.followup.send(
            "Could not create the giveaway. Check the bot's channel permissions.",
            ephemeral=True
        )


@bot.tree.command(
    name="endgiveaway",
    description="End an active giveaway early."
)
@app_commands.describe(message_id="ID of the giveaway message")
async def endgiveaway_slash(
    interaction: discord.Interaction,
    message_id: str
):
    if not giveaway_authorized(interaction):
        await interaction.response.send_message(
            "❌ You don't have permission to end giveaways.",
            ephemeral=True
        )
        return

    if not message_id.isdigit():
        await interaction.response.send_message(
            "❌ Enter a valid message ID.",
            ephemeral=True
        )
        return

    with sqlite3.connect(GIVEAWAY_DB) as conn:
        row = conn.execute(
            "SELECT guild_id, status FROM giveaways WHERE message_id = ?",
            (int(message_id),)
        ).fetchone()

    if row is None or row[0] != interaction.guild.id:
        await interaction.response.send_message(
            "❌ Giveaway not found in this server.",
            ephemeral=True
        )
        return

    if row[1] != "active":
        await interaction.response.send_message(
            "❌ This giveaway has already ended.",
            ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True)
    await finish_giveaway(bot, int(message_id))

    await interaction.followup.send(
        "✅ Giveaway ended.",
        ephemeral=True
    )


@bot.tree.command(
    name="reroll",
    description="Choose a new giveaway winner."
)
@app_commands.describe(message_id="ID of the giveaway message")
async def reroll_slash(
    interaction: discord.Interaction,
    message_id: str
):
    if not giveaway_authorized(interaction):
        await interaction.response.send_message(
            "❌ You don't have permission to reroll giveaways.",
            ephemeral=True
        )
        return

    if not message_id.isdigit():
        await interaction.response.send_message(
            "❌ Enter a valid message ID.",
            ephemeral=True
        )
        return

    mid = int(message_id)

    with sqlite3.connect(GIVEAWAY_DB) as conn:
        row = conn.execute(
            """SELECT guild_id, channel_id, prize, winners_count, ends_at, status
               FROM giveaways WHERE message_id = ?""",
            (mid,)
        ).fetchone()

        if row is None or row[0] != interaction.guild.id:
            await interaction.response.send_message(
                "❌ Giveaway not found in this server.",
                ephemeral=True
            )
            return

        if row[5] != "ended":
            await interaction.response.send_message(
                "❌ End the giveaway before rerolling.",
                ephemeral=True
            )
            return

        old_winners = conn.execute(
            """SELECT position, user_id FROM giveaway_winners
               WHERE message_id = ?""",
            (mid,)
        ).fetchall()

        entrants = [
            item[0] for item in conn.execute(
                "SELECT user_id FROM giveaway_entries WHERE message_id = ?",
                (mid,)
            ).fetchall()
        ]

        previous_ids = [item[1] for item in old_winners]
        candidates = [uid for uid in entrants if uid not in previous_ids]

        if not candidates:
            await interaction.response.send_message(
                "❌ There are no new eligible participants for a reroll.",
                ephemeral=True
            )
            return

        new_winner = random.choice(candidates)
        position = random.choice(
            [item[0] for item in old_winners]
        ) if old_winners else 1

        conn.execute(
            """DELETE FROM giveaway_winners
               WHERE message_id = ? AND position = ?""",
            (mid, position)
        )

        conn.execute(
            """INSERT INTO giveaway_winners
               (message_id, user_id, position) VALUES (?, ?, ?)""",
            (mid, new_winner, position)
        )

        updated_winners = [
            item[0] for item in conn.execute(
                """SELECT user_id FROM giveaway_winners
                   WHERE message_id = ? ORDER BY position""",
                (mid,)
            ).fetchall()
        ]

        conn.commit()

    try:
        reroll_member = interaction.guild.get_member(new_winner)
        if reroll_member is None:
            reroll_member = await interaction.guild.fetch_member(new_winner)
        await reroll_member.send(
            f"🎉 Congratulations! You were selected as a new winner "
            f"of **{row[2]}** in **{interaction.guild.name}**!"
        )
    except (discord.Forbidden, discord.HTTPException) as error:
        print(f"Could not DM reroll winner {new_winner}: {error}")
    except Exception as error:
        print(f"Reroll winner DM error: {error}")

    channel = interaction.guild.get_channel(row[1])

    if channel:
        try:
            message = await channel.fetch_message(mid)
            entrant_count = len(entrants)

            await message.edit(
                embed=make_giveaway_embed(
                    row[2],
                    row[3],
                    row[4],
                    entrant_count,
                    updated_winners,
                    ended=True
                ),
                view=None
            )
        except discord.HTTPException:
            pass

        await channel.send(
            f"🎉 New giveaway winner: <@{new_winner}>! "
            f"Prize: **{row[2]}**",
            allowed_mentions=discord.AllowedMentions(users=True)
        )

    await interaction.response.send_message(
        f"✅ New winner selected: <@{new_winner}>",
        ephemeral=True
    )


# START
# =========================================================

bot.run(TOKEN)