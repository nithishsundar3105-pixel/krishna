import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

# --------------------------------------------------
# Configuration
# --------------------------------------------------

RPC = "https://rpc.ankr.com/bsc/5e1fc5d2bf7094628b5d570f6667413c181a0523999b7ee7facfb48ff7b56b20"

FACTORY = Web3.to_checksum_address(
    "0xcA143Ce32Fe78f1f7019d7d551a6402fC5350c73"
)

ABI = [
    {
        "anonymous": False,
        "inputs": [
            {
                "indexed": True,
                "internalType": "address",
                "name": "token0",
                "type": "address"
            },
            {
                "indexed": True,
                "internalType": "address",
                "name": "token1",
                "type": "address"
            },
            {
                "indexed": False,
                "internalType": "address",
                "name": "pair",
                "type": "address"
            },
            {
                "indexed": False,
                "internalType": "uint256",
                "name": "",
                "type": "uint256"
            }
        ],
        "name": "PairCreated",
        "type": "event"
    }
]

CANONICAL_FILE = Path("canonical/unique.txt")

EXCLUDED_SUFFIXES = [
    "7777"
]

IST = timezone(timedelta(hours=5, minutes=30))

w3 = Web3(
    Web3.HTTPProvider(RPC)
)

w3.middleware_onion.inject(
    ExtraDataToPOAMiddleware,
    layer=0
)
factory = w3.eth.contract(
    address=FACTORY,
    abi=ABI
)


# --------------------------------------------------
# Input
# --------------------------------------------------

if len(sys.argv) < 2:
    print("Usage:")
    print("python unique.py YYYY-MM-DD")
    sys.exit(1)

IST_DAY = sys.argv[1]

try:
    datetime.strptime(IST_DAY, "%Y-%m-%d")
except ValueError:
    print("Invalid date. Expected YYYY-MM-DD")
    sys.exit(1)


# --------------------------------------------------
# Utility
# --------------------------------------------------

def sleep(ms):
    time.sleep(ms / 1000)


# --------------------------------------------------
# IST date -> timestamp window
# --------------------------------------------------

def get_ist_window(day):

    start = datetime.strptime(
        day,
        "%Y-%m-%d"
    ).replace(tzinfo=IST)

    end = start + timedelta(days=1)

    return {
        "start_timestamp": int(start.timestamp()),
        "end_timestamp": int(end.timestamp())
    }


# --------------------------------------------------
# Timestamp -> BSC block
# --------------------------------------------------

def find_block_by_timestamp(target_timestamp):

    latest = w3.eth.get_block("latest")

    low = 1
    high = latest["number"]

    while low < high:

        mid = (low + high) // 2

        block = w3.eth.get_block(mid)

        if block["timestamp"] < target_timestamp:
            low = mid + 1
        else:
            high = mid

    return low


# --------------------------------------------------
# Safe PairCreated log retrieval
# --------------------------------------------------

def get_past_logs_safe(
    event,
    from_block,
    to_block
):

    try:

        sleep(50)

        return event.get_logs(
            from_block=from_block,
            to_block=to_block
        )

    except Exception as error:

        error_msg = str(error)
        error_repr = repr(error)

        # ------------------------------------------
        # RPC query limits
        # ------------------------------------------

        limit_errors = [
            "-32005",
            "-32602",
            "-32062",
            "10000 results",
            "exceeds limit of 10000",
            "Block range is too large"
        ]

        if any(
            item.lower() in error_repr.lower()
            for item in limit_errors
        ):

            if from_block >= to_block:
                raise Exception(
                    f"Single block {from_block} "
                    "exceeds RPC internal limits."
                )

            mid_block = (
                from_block + to_block
            ) // 2

            print(
                f"[Info] RPC limit hit. "
                f"Splitting {from_block} -> {to_block}"
            )

            first_half = get_past_logs_safe(
                event,
                from_block,
                mid_block
            )

            second_half = get_past_logs_safe(
                event,
                mid_block + 1,
                to_block
            )

            return first_half + second_half

        # ------------------------------------------
        # Rate limiting
        # ------------------------------------------

        if (
            "429" in error_msg
            or "Too Many Requests" in error_msg
        ):

            print(
                "[Warning] Rate limit hit. "
                "Backing off for 2.5 seconds..."
            )

            sleep(2500)

            return get_past_logs_safe(
                event,
                from_block,
                to_block
            )

        raise


# --------------------------------------------------
# Load canonical registry
# --------------------------------------------------

def load_canonical():

    canonical = set()

    if not CANONICAL_FILE.exists():

        CANONICAL_FILE.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        return canonical

    data = CANONICAL_FILE.read_text(
        encoding="utf-8"
    ).splitlines()

    for address in data:

        address = address.strip().lower()

        if address:
            canonical.add(address)

    return canonical


# --------------------------------------------------
# Month folder naming
# --------------------------------------------------
def month_folder(month):
    names = [
        "January", "February", "March",
        "April", "May", "June",
        "July", "August", "September",
        "October", "November", "December"
    ]

    return f"{month:02d}-{names[month - 1]}"


# --------------------------------------------------
# Main
# --------------------------------------------------

def main():

    start_timestamp, end_timestamp = (
        get_ist_window(IST_DAY).values()
    )

    print(
        f"Resolving block ranges for {IST_DAY}..."
    )

    from_block = find_block_by_timestamp(
        start_timestamp
    )

    to_block = (
        find_block_by_timestamp(
            end_timestamp
        ) - 1
    )

    print(f"IST Day : {IST_DAY}")

    print(
        f"Blocks  : {from_block} -> {to_block}"
    )

    print("Fetching events safely...")

    # ------------------------------------------
    # Fetch PairCreated events
    # ------------------------------------------

    event = factory.events.PairCreated()

    events = get_past_logs_safe(
        event,
        from_block,
        to_block
    )

    print(
        f"PairCreated events retrieved: {len(events)}"
    )

    # ------------------------------------------
    # Canonical registry
    # ------------------------------------------

    canonical = load_canonical()

    before = len(canonical)

    newly_discovered = []

    excluded_by_suffix = 0

    # ------------------------------------------
    # Process token address
    # ------------------------------------------

    def process_address(address):

        nonlocal excluded_by_suffix

        address = address.lower()

        address_without_0x = (
            address[2:]
            if address.startswith("0x")
            else address
        )

        # Exclude suffixes

        if any(
            address_without_0x.endswith(suffix)
            for suffix in EXCLUDED_SUFFIXES
        ):

            excluded_by_suffix += 1
            return

        # Already known

        if address in canonical:
            return

        # New canonical token

        canonical.add(address)

        newly_discovered.append(address)

    # ------------------------------------------
    # Process all PairCreated events
    # ------------------------------------------

    for event_data in events:

        process_address(
            event_data["args"]["token0"]
        )

        process_address(
            event_data["args"]["token1"]
        )

    # ------------------------------------------
    # Append new tokens to canonical
    # ------------------------------------------

    if newly_discovered:

        existing_content = (
            CANONICAL_FILE.read_text(
                encoding="utf-8"
            )
            if CANONICAL_FILE.exists()
            else ""
        )

        prefix = (
            "\n"
            if existing_content and not existing_content.endswith("\n")
            else ""
        )

        with CANONICAL_FILE.open(
            "a",
            encoding="utf-8"
        ) as file:

            file.write(
                prefix + "\n".join(newly_discovered)
            )

    # ------------------------------------------
    # Daily discovery file
    # ------------------------------------------

    # ------------------------------------------
    # Daily discovery file
# ------------------------------------------

    year, month, day = IST_DAY.split("-")

    discovery_dir = (
    Path("discovery")
    / year
    / month_folder(int(month))
)

    discovery_file = (
    discovery_dir / f"{int(day):02d}.txt"
)

# Create all missing parent directories
    discovery_dir.mkdir(
    parents=True,
    exist_ok=True
)

# Create or overwrite daily file
    discovery_file.write_text(
    "\n".join(newly_discovered),
    encoding="utf-8"
)
    # ------------------------------------------
    # Summary
    # ------------------------------------------

    print()

    print("========== SUMMARY ==========")

    print(
        f"PairCreated events : {len(events)}"
    )

    print(
        f"Known before       : {before}"
    )

    print(
        f"Excluded suffixes  : {excluded_by_suffix}"
    )

    print(
        f"New discoveries    : {len(newly_discovered)}"
    )

    print(
        f"Canonical size     : {len(canonical)}"
    )

    print(
        f"Discovery file     : {discovery_file}"
    )

    print("=============================")


# --------------------------------------------------
# Execute
# --------------------------------------------------

if __name__ == "__main__":

    try:
        main()

    except Exception as error:

        print(f"[Error] {error}")
        sys.exit(1)



