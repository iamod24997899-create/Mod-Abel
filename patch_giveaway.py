from pathlib import Path
import re
import sys

path = Path("bot.py")
source = path.read_text(encoding="utf-8")

def replace_section(start, end, replacement):
    global source
    a = source.find(start)
    if a < 0:
        raise RuntimeError(f"Start marker not found: {start}")
    b = source.find(end, a + len(start))
    if b < 0:
        raise RuntimeError(f"End marker not found: {end}")
    source = source[:a] + replacement.rstrip() + "\n\n\n" + source[b:]

# Database migration
replace_section(
    "def init_giveaway_db():",
    "def giveaway_authorized(interaction):",
    r'''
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
'''
)

# Permission helpers
replace_section(
    "def giveaway_authorized(interaction):",
    "def make_giveaway_embed(",
    r'''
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
'''
)

# Giveaway embed
replace_section(
    "def make_giveaway_embed(",
    "class GiveawayView(discord.ui.View):",
    r'''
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


class GiveawayParticipantsView(discord.ui.View):
    def __init__(self, pages):
        super().__init__(timeout=180)
        self.pages = pages
        self.index = 0
        self.previous_button.disabled = True
        self.next_button.disabled = len(pages) <= 1

    async def update_page(self, interaction):
        embed = discord.Embed(
            title=f"Giveaway Participants ({self.index + 1}/{len(self.pages)})",
            description=self.pages[self.index],
            color=discord.Color.blurple()
        )
        self.previous_button.disabled = self.index == 0
        self.next_button.disabled = self.index >= len(self.pages) - 1
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(
        label="Previous",
        style=discord.ButtonStyle.secondary,
        custom_id="abel_giveaway:participants_previous"
    )
    async def previous_button(self, interaction, button):
        if self.index > 0:
            self.index -= 1
        await self.update_page(interaction)

    @discord.ui.button(
        label="Next",
        style=discord.ButtonStyle.secondary,
        custom_id="abel_giveaway:participants_next"
    )
    async def next_button(self, interaction, button):
        if self.index < len(self.pages) - 1:
            self.index += 1
        await self.update_page(interaction)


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

        pages = giveaway_participant_pages(interaction.guild, user_ids)
        view = GiveawayParticipantsView(pages)
        embed = discord.Embed(
            title=f"Giveaway Participants ({len(user_ids)} total)",
            description=pages[0],
            color=discord.Color.blurple()
        )
        await interaction.response.send_message(
            embed=embed,
            view=view if len(pages) > 1 else None,
            ephemeral=True
        )
'''
)

# Finish giveaway, including winner DMs
replace_section(
    "async def finish_giveaway(bot_instance, message_id):",
    "async def giveaway_auto_end_loop(bot_instance):",
    r'''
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
'''
)

# Giveaway creation command
replace_section(
    "@bot.tree.command(\n    name=\"giveaway\",",
    "@bot.tree.command(\n    name=\"endgiveaway\",",
    r'''
@bot.tree.command(
    name="giveaway",
    description="Create a new giveaway."
)
@app_commands.describe(
    prize="The prize of the giveaway",
    duration_minutes="Duration in minutes (1-10080)",
    winners="Number of winners (1-20)",
    channel="Channel where the giveaway will be posted",
    required_role="Optional role required to enter"
)
async def giveaway_slash(
    interaction: discord.Interaction,
    prize: app_commands.Range[str, 1, 200],
    duration_minutes: app_commands.Range[int, 1, 10080],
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
    ends_at = datetime.now(timezone.utc).timestamp() + duration_minutes * 60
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
    name="giveawayremove",
    description="Remove a participant from an active giveaway."
)
@app_commands.describe(
    message_id="ID of the giveaway message",
    member="Participant to remove"
)
async def giveawayremove_slash(
    interaction: discord.Interaction,
    message_id: str,
    member: discord.Member
):
    if not giveaway_manage_participants_authorized(interaction):
        await interaction.response.send_message(
            "You don't have permission to remove giveaway participants.",
            ephemeral=True
        )
        return

    if not message_id.isdigit():
        await interaction.response.send_message(
            "Enter a valid giveaway message ID.",
            ephemeral=True
        )
        return

    mid = int(message_id)
    with sqlite3.connect(GIVEAWAY_DB) as conn:
        row = conn.execute(
            "SELECT guild_id, status FROM giveaways WHERE message_id = ?",
            (mid,)
        ).fetchone()

        if row is None or row[0] != interaction.guild.id:
            await interaction.response.send_message(
                "Giveaway not found in this server.",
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
            (mid, member.id)
        )
        conn.commit()

    if cursor.rowcount == 0:
        await interaction.response.send_message(
            "That member is not participating in this giveaway.",
            ephemeral=True
        )
        return

    await interaction.response.send_message(
        f"Removed {member.mention} from the giveaway.",
        ephemeral=True
    )
'''
)

# Add a DM when reroll selects a new winner
needle = '    channel = interaction.guild.get_channel(row[1])'
pos = source.find(needle, source.find('async def reroll_slash'))
if pos < 0:
    raise RuntimeError("Could not locate reroll channel section")

dm_code = r'''    try:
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

'''
source = source[:pos] + dm_code + source[pos:]

path.write_text(source, encoding="utf-8")
print("Giveaway system updated successfully.")
