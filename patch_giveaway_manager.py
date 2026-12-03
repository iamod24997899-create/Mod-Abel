from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("bot.py")
source = path.read_text(encoding="utf-8")

backup = Path(
    f"bot_backup_giveaway_manager_{datetime.now().strftime('%Y%m%d_%H%M%S')}.py"
)
shutil.copy2(path, backup)
print(f"Backup created: {backup}")

# Replace the participants view.
start_marker = "class GiveawayParticipantsView(discord.ui.View):"
end_marker = "class GiveawayView(discord.ui.View):"

if source.count(start_marker) != 1 or source.count(end_marker) != 1:
    raise SystemExit("Could not identify the participants view safely.")

start = source.index(start_marker)
end = source.index(end_marker, start)

new_classes = '''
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

            description = "\\\\n".join(lines)
        else:
            description = "No participants have entered this giveaway yet."

        if self.selected_user_id is not None:
            description += (
                f"\\\\n\\\\n**Selected:** <@{self.selected_user_id}>"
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


'''

source = source[:start] + new_classes + source[end:]

# Replace the old participants view creation and fix the view=None error.
old_view_block = '''        pages = giveaway_participant_pages(interaction.guild, user_ids)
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

new_view_block = '''        view = GiveawayParticipantsView(
            interaction.guild,
            interaction.message.id,
            user_ids
        )
        await interaction.response.send_message(
            embed=view.make_embed(),
            view=view,
            ephemeral=True
        )
'''

if source.count(old_view_block) != 1:
    raise SystemExit("Could not locate the old participants view call.")

source = source.replace(old_view_block, new_view_block, 1)

# Remove the /giveawayremove command only.
remove_start_marker = '@bot.tree.command(\n    name="giveawayremove"'
end_command_marker = '@bot.tree.command(\n    name="endgiveaway"'

if source.count(remove_start_marker) != 1:
    raise SystemExit("Could not locate exactly one giveawayremove command.")

remove_start = source.index(remove_start_marker)
remove_end = source.index(end_command_marker, remove_start)

source = source[:remove_start] + source[remove_end:]

# Verify the result before writing.
if 'name="giveawayremove"' in source:
    raise SystemExit("giveawayremove still exists. No changes written.")

if source.count("class GiveawayParticipantsView") != 1:
    raise SystemExit("Participants view verification failed.")

path.write_text(source, encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("Participants selector and Remove Participant button added.")
print("/giveawayremove command removed from bot.py.")
print("view=None error fixed.")
print("Syntax check passed.")
print(f"Backup: {backup}")


