from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("bot.py")
source = path.read_text(encoding="utf-8")

backup = Path(
    f"bot_backup_giveaway_buttons_{datetime.now().strftime('%Y%m%d_%H%M%S')}.py"
)
shutil.copy2(path, backup)
print(f"Backup created: {backup}")

# Remove the second GiveawayView, which overrides the correct one.
marker = "class GiveawayView(discord.ui.View):"
positions = []
start = 0

while True:
    pos = source.find(marker, start)
    if pos == -1:
        break
    positions.append(pos)
    start = pos + len(marker)

if len(positions) != 2:
    raise SystemExit(
        f"Expected 2 GiveawayView classes, found {len(positions)}. No changes made."
    )

second_start = positions[1]
finish_start = source.find("async def finish_giveaway", second_start)

if finish_start == -1:
    raise SystemExit("Could not locate finish_giveaway. No changes made.")

source = source[:second_start] + source[finish_start:]

# Add a helper to refresh the public giveaway embed.
helper_marker = "\n\ndef giveaway_participant_pages"

helper = '''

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
'''

if source.count(helper_marker) != 1:
    raise SystemExit("Could not locate participant pages insertion point.")

source = source.replace(helper_marker, helper + helper_marker, 1)

# Refresh the embed after a successful entry.
entry_block = '''        await interaction.response.send_message(
            "You successfully entered the giveaway!",
            ephemeral=True
        )
'''

if source.count(entry_block) != 1:
    raise SystemExit("Could not locate the unique entry success block.")

source = source.replace(
    entry_block,
    entry_block + '''        await refresh_giveaway_message(
            interaction.client, message_id
        )
''',
    1
)

# Refresh the embed after a participant is removed.
remove_block = '''    await interaction.response.send_message(
        f"Removed {member.mention} from the giveaway.",
        ephemeral=True
    )
'''

if source.count(remove_block) != 1:
    raise SystemExit("Could not locate the participant removal success block.")

source = source.replace(
    remove_block,
    remove_block + '''    await refresh_giveaway_message(
        interaction.client, mid
    )
''',
    1
)

path.write_text(source, encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("Giveaway buttons and live participant counter updated.")
print("Syntax check passed.")
print("Remaining GiveawayView classes:", source.count(marker))
