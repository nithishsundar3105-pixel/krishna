import sys
from pathlib import Path

DISCOVERY_DIR = Path("discovery")
MIN_LINES = 100


def count_lines(file):
    with file.open("r", encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())


def main():

    if not DISCOVERY_DIR.exists():
        print("[Error] Discovery directory does not exist.")
        sys.exit(1)

    files = sorted(DISCOVERY_DIR.rglob("*.txt"))

    failed = 0

    for file in files:

        lines = count_lines(file)

        if lines <= MIN_LINES:
            print(f"{file} : {lines} lines")
            failed += 1

    if failed == 0:
        print("All discovery files have more than 100 lines.")

    else:
        print(f"\nTotal files failing: {failed}")


if __name__ == "__main__":
    main()