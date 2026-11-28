
import calendar
import sys
from pathlib import Path

DISCOVERY_DIR = Path("discovery")


def check_year(year_dir):

    year = int(year_dir.name)
    missing = []

    for month in range(1, 13):

        month_name = calendar.month_name[month]

        month_dir = (
            year_dir / f"{month:02d}-{month_name}"
        )

        if not month_dir.exists():
            for day in range(1, calendar.monthrange(year, month)[1] + 1):
                missing.append(
                    f"{year}/{month:02d}-{month_name}/{day:02d}.txt"
                )
            continue

        total_days = calendar.monthrange(year, month)[1]

        for day in range(1, total_days + 1):

            file = month_dir / f"{day:02d}.txt"

            if not file.exists():
                missing.append(
                    f"{year}/{month:02d}-{month_name}/{day:02d}.txt"
                )

    return missing


def main():

    if not DISCOVERY_DIR.exists():
        print("[Error] Discovery directory does not exist.")
        sys.exit(1)

    year_dirs = sorted(
        path for path in DISCOVERY_DIR.iterdir()
        if path.is_dir() and path.name.isdigit()
    )

    if not year_dirs:
        print("[Error] No year directories found.")
        sys.exit(1)

    for year_dir in year_dirs:

        missing = check_year(year_dir)

        print(f"\n========== {year_dir.name} ==========")

        if missing:

            for file in missing:
                print(f"[MISSING] {file}")

            print(f"Missing dates: {len(missing)}")

        else:
            print("All dates present.")

    print("\n========== COMPLETE ==========")


if __name__ == "__main__":
    main()
