
import json
import re
import sys
import time
import math
import requests

from pathlib import Path
from datetime import datetime, timezone


# ---------- CONFIGURATION ----------

API_BASE = "https://api.dexscreener.com/token-pairs/v1/bsc"

REQUESTS_PER_MINUTE = 300
REQUEST_INTERVAL = 60 / REQUESTS_PER_MINUTE

MAX_ATTEMPTS = 2
REQUEST_TIMEOUT = 15
DEFAULT_429_WAIT = 60

last_request_time = 0.0
cooldown_until = 0.0


# ---------- DATE ----------

def parse_date(value):

    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value or ""):
        raise ValueError()

    date = datetime.strptime(value, "%Y-%m-%d")

    if date.strftime("%Y-%m-%d") != value:
        raise ValueError()

    return date.year, date.month, date.day


def month_folder(month):

    names = [
        "January", "February", "March", "April",
        "May", "June", "July", "August",
        "September", "October", "November", "December"
    ]

    return f"{month:02d}-{names[month - 1]}"


# ---------- UTILITIES ----------

def utc_now():

    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def valid_address(address):

    return bool(re.fullmatch(r"0x[a-fA-F0-9]{40}", address))


def wait_for_cooldown():

    while cooldown_until > time.time():

        remaining = cooldown_until - time.time()

        time.sleep(remaining)


# ---------- RATE LIMITER ----------

def rate_limited_get(url):

    global last_request_time

    while True:

        now = time.monotonic()

        elapsed = now - last_request_time

        if elapsed >= REQUEST_INTERVAL:
            break

        time.sleep(REQUEST_INTERVAL - elapsed)

    last_request_time = time.monotonic()

    return requests.get(
        url,
        timeout=REQUEST_TIMEOUT
    )


# ---------- FILE HANDLING ----------

def load_records(file):

    records = {}

    if not file.exists():
        return records

    with open(file, "r", encoding="utf-8") as f:

        for line_number, line in enumerate(f, 1):

            if not line.strip():
                continue

            record = json.loads(line)

            address = record.get("address")

            if not isinstance(address, str) or not valid_address(address):
                raise ValueError()

            if record.get("status") not in ("ok", "Error"):
                raise ValueError()

            records[address.lower()] = record

    return records


def save_records(file, records):

    temp = Path(str(file) + ".tmp")

    with open(temp, "w", encoding="utf-8") as f:

        for record in records.values():

            f.write(
                json.dumps(record, separators=(",", ":")) + "\n"
            )

    temp.replace(file)


# ---------- LIQUIDITY RETRIEVAL ----------

def get_liquidity(address):

    global cooldown_until

    for attempt in range(MAX_ATTEMPTS):

        try:

            wait_for_cooldown()

            response = rate_limited_get(
                f"{API_BASE}/{address}"
            )

            if response.status_code == 429:

                try:

                    delay = float(
                        response.headers.get(
                            "Retry-After",
                            DEFAULT_429_WAIT
                        )
                    )

                except (ValueError, TypeError):

                    delay = DEFAULT_429_WAIT

                delay = max(0, delay)

                cooldown_until = max(
                    cooldown_until,
                    time.time() + delay
                )

                raise ValueError()

            response.raise_for_status()

            pairs = response.json()

            if not isinstance(pairs, list):
                raise ValueError()

            total = 0.0

            for pair in pairs:

                if not isinstance(pair, dict):
                    raise ValueError()

                liquidity_data = pair.get("liquidity")

                if not isinstance(liquidity_data, dict):
                    raise ValueError()

                raw = liquidity_data.get("usd")

                if raw is None or isinstance(raw, bool):
                    raise ValueError()

                liquidity = float(raw)

                if not math.isfinite(liquidity) or liquidity < 0:
                    raise ValueError()

                total += liquidity

                if not math.isfinite(total):
                    raise ValueError()

            return {
                "address": address,
                "liquidity": round(total, 2),
                "status": "ok",
                "pairCount": len(pairs),
                "checkedAt": utc_now()
            }

        except Exception:

            if attempt + 1 < MAX_ATTEMPTS:

                remaining = max(
                    0,
                    cooldown_until - time.time()
                )

                time.sleep(max(2 ** attempt, remaining))

    # Both attempts failed.

    return {
        "address": address,
        "liquidity": None,
        "status": "Error",
        "pairCount": 0,
        "checkedAt": utc_now()
    }


# ---------- MAIN ----------

def main():

    if len(sys.argv) < 2:
        return

    try:

        year, month, day = parse_date(sys.argv[1])

    except Exception:
        return

    folder = month_folder(month)
    padded_day = f"{day:02d}"

    # Discovery input

    input_file = (
        Path("discovery")
        / str(year)
        / folder
        / f"{padded_day}.txt"
    )

    # Worth output

    output_dir = (
        Path("worth")
        / str(year)
        / folder
    )

    output_file = output_dir / f"{padded_day}.jsonl"

    if not input_file.exists():
        return

    try:

        addresses = input_file.read_text(
            encoding="utf-8"
        ).splitlines()

        records = load_records(output_file)

    except Exception:
        return

    output_dir.mkdir(parents=True, exist_ok=True)

    # ---------- ADDRESS FILTERING ----------

    seen = set()
    valid_addresses = []
    pending = []

    for address in addresses:

        address = address.strip()

        if not address:
            continue

        if not valid_address(address):
            continue

        # Exclude addresses ending with 4444.

        if address.lower().endswith("4444"):
            continue

        key = address.lower()

        if key in seen:
            continue

        seen.add(key)
        valid_addresses.append(address)

        previous = records.get(key)

        if previous and previous.get("status") == "ok":
            continue

        pending.append(address)

    # ---------- PROCESSING ----------

    for address in pending:

        key = address.lower()

        try:

            record = get_liquidity(address)

        except Exception:

            record = {
                "address": address,
                "liquidity": None,
                "status": "Error",
                "pairCount": 0,
                "checkedAt": utc_now()
            }

        records[key] = record

        # Save immediately after every address.

        save_records(output_file, records)

    # ---------- SUMMARY ----------

    successful = sum(
        1
        for address in valid_addresses
        if records.get(address.lower(), {}).get("status") == "ok"
    )

    failed = len(valid_addresses) - successful

    print("\n========== SUMMARY ==========")
    print(f"Input   : {input_file}")
    print(f"Output  : {output_file}")
    print(f"Total   : {len(valid_addresses)}")
    print(f"Success : {successful}")
    print(f"Failed  : {failed}")
    print(f"Records : {len(records)}")
    print("=============================")


# ---------- EXECUTION ----------

if __name__ == "__main__":

    try:

        main()

    except KeyboardInterrupt:
        pass

    except Exception:
        sys.exit(1)
