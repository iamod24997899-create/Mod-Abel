from pathlib import Path
from datetime import datetime
import py_compile
import shutil

path = Path("bot.py")
source = path.read_text(encoding="utf-8")

backup = Path(
    f"bot_backup_giveaway_duration_{datetime.now().strftime('%Y%m%d_%H%M%S')}.py"
)
shutil.copy2(path, backup)
print(f"Backup created: {backup}")

replacements = [
    (
        'duration_minutes="Duration in minutes (1-10080)"',
        'duration="Examples: 10S (seconds), 1M (minute), 1H (hour), 1D (day)"'
    ),
    (
        'duration_minutes: app_commands.Range[int, 1, 10080],',
        'duration: str,'
    ),
    (
        '    ends_at = datetime.now(timezone.utc).timestamp() + duration_minutes * 60\n',
        '''    duration_seconds = parse_duration(duration)

    if duration_seconds is None or duration_seconds < 1:
        await interaction.followup.send(
            "Invalid duration. Use formats such as `10S`, `1M`, `1H` or `1D`.",
            ephemeral=True
        )
        return

    ends_at = datetime.now(timezone.utc).timestamp() + duration_seconds
'''
    )
]

for old, new in replacements:
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"ERROR: Expected exactly one occurrence, found {count}: {old}"
        )
    source = source.replace(old, new, 1)

path.write_text(source, encoding="utf-8")

py_compile.compile(str(path), doraise=True)

print("Giveaway duration updated successfully.")
print("Syntax check passed.")
