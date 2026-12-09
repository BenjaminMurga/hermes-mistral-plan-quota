#!/usr/bin/env python3
"""Verify that a Hermes provider bills the Mistral plan allowance, not the API allowance.

Reads /v1/billing/budget before and after one call and reports the delta.
The billing endpoint is the only source of truth: configuration alone proves nothing.

Usage
-----
Automated (runs one Hermes call itself):

    python verify.py --provider mistral-plan -m mistral-vibe-cli-latest

Manual (you send the message from the app yourself between the two steps):

    python verify.py --before
    ... send one message in Hermes ...
    python verify.py --after

Exit codes: 0 = PASS, 1 = FAIL, 2 = could not measure.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

BUDGET_URL = "https://api.mistral.ai/v1/billing/budget"
STATE_FILE = os.path.join(tempfile.gettempdir(), "hermes-mistral-quota-before.json")


# --------------------------------------------------------------------------- key

def find_key() -> tuple[str, str]:
    """Return (key, source). Never prints the key."""
    key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if key:
        return key, "environment (MISTRAL_API_KEY)"

    homes = [os.environ.get("HERMES_HOME", ""), os.path.expanduser("~/.hermes")]
    for home in [h for h in homes if h]:
        for name in (".env", "config.env"):
            path = os.path.join(home, name)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    for line in fh:
                        if line.startswith("MISTRAL_API_KEY="):
                            value = line.split("=", 1)[1].strip().strip('"').strip("'")
                            if value:
                                return value, path
            except OSError:
                continue
    return "", "not found"


# ------------------------------------------------------------------------ budget

def read_budget(key: str) -> dict:
    request = urllib.request.Request(BUDGET_URL, headers={"Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "ignore")[:200]
        raise SystemExit(f"billing endpoint returned HTTP {exc.code}: {detail}")
    except Exception as exc:  # network, DNS, TLS
        raise SystemExit(f"could not reach the billing endpoint: {exc}")

    try:
        vibe = data["vibe_budget"]
        api = data["api_budget"]
    except KeyError:
        raise SystemExit(
            "the response has no vibe_budget/api_budget. This plan carries no separate "
            "plan allowance, so this tool does not apply.\n" + json.dumps(data)[:400]
        )

    return {
        "vibe_pct": float(vibe["usage_percentage"]),
        "api_pct": float(api["usage_percentage"]),
        "vibe_usd": float(vibe["usage_percentage"]) / 100 * float(vibe["initial_budget"]),
        "api_usd": float(api["usage_percentage"]) / 100 * float(api["initial_budget"]),
        "vibe_limit": float(vibe["initial_budget"]),
        "api_limit": float(api["initial_budget"]),
    }


def line(label: str, snap: dict) -> str:
    return (
        f"{label:<7} vibe ${snap['vibe_usd']:.5f} ({snap['vibe_pct']:.4f}% of "
        f"${snap['vibe_limit']:.0f})   api ${snap['api_usd']:.5f} "
        f"({snap['api_pct']:.4f}% of ${snap['api_limit']:.0f})"
    )


def compare(before: dict, after: dict) -> int:
    dv = after["vibe_usd"] - before["vibe_usd"]
    da = after["api_usd"] - before["api_usd"]
    print()
    print(f"{'DELTA':<7} vibe {dv:+.6f}   api {da:+.6f}")
    print()

    # A real Hermes turn moves the counter by cents, not by fractions of a cent.
    # Anything smaller is settlement noise or a concurrent call, and passing on it
    # would certify a run that never happened.
    if dv > 0 and abs(da) < 1e-6:
        if dv < 5e-4:
            print("INCONCLUSIVE — the plan counter moved, but by less than a real turn costs.")
            print("That is noise or another call settling, not proof.")
            print("Repeat with a longer prompt, and restart the gateway if you just")
            print("enabled or disabled a plugin.")
            return 2
        print("PASS — the plan allowance was charged, the API allowance was not.")
        return 0
    if abs(dv) < 1e-9 and da > 0:
        print("FAIL — the API allowance was charged. The routing metadata is missing,")
        print("       or the call did not use the provider you measured.")
        return 1
    print("INCONCLUSIVE — no allowance moved measurably.")
    print("Re-run with a longer prompt: a one-token reply can cost less than the")
    print("endpoint's reported resolution.")
    return 2


# ---------------------------------------------------------------------- hermes

def find_hermes() -> str | None:
    for pattern in (
        "C:/Program Files/WindowsApps/NousResearchInc.HermesAgent_*/app/resources/agent-payload/bin/hermes.exe",
        os.path.expanduser("~/.local/bin/hermes"),
        "/usr/local/bin/hermes",
        "/opt/homebrew/bin/hermes",
    ):
        found = sorted(glob.glob(pattern))
        if found:
            return found[-1]
    from shutil import which
    return which("hermes")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", help="Hermes provider to exercise")
    parser.add_argument("-m", "--model", help="model id for the automated call")
    parser.add_argument("--prompt", default="Reply with exactly: OK", help="prompt for the automated call")
    parser.add_argument("--before", action="store_true", help="record the baseline and exit")
    parser.add_argument("--after", action="store_true", help="compare against the stored baseline")
    args = parser.parse_args()

    key, source = find_key()
    if not key:
        print("No MISTRAL_API_KEY found in the environment or in $HERMES_HOME/.env.", file=sys.stderr)
        print("Add it to that file yourself; do not paste it into a chat.", file=sys.stderr)
        return 2
    print(f"key: {source} (not shown)")

    if args.after:
        if not os.path.isfile(STATE_FILE):
            print(f"No baseline at {STATE_FILE}. Run with --before first.", file=sys.stderr)
            return 2
        with open(STATE_FILE, encoding="utf-8") as fh:
            before = json.load(fh)
        after = read_budget(key)
        print(line("BEFORE", before))
        print(line("AFTER", after))
        return compare(before, after)

    before = read_budget(key)
    print(line("BEFORE", before))

    if args.before:
        with open(STATE_FILE, "w", encoding="utf-8") as fh:
            json.dump(before, fh)
        print(f"\nBaseline saved to {STATE_FILE}. Send one message in Hermes, then run --after.")
        return 0

    if not args.provider:
        parser.error("give --provider (automated), or --before/--after (manual)")

    hermes = find_hermes()
    if not hermes:
        print("Hermes CLI not found. Use --before / --after and send the message yourself.", file=sys.stderr)
        return 2

    command = [hermes, "-z", args.prompt, "--provider", args.provider]
    if args.model:
        command += ["-m", args.model]
    print(f"\nrunning: {os.path.basename(hermes)} -z <prompt> --provider {args.provider}"
          + (f" -m {args.model}" if args.model else ""))

    completed = subprocess.run(command, capture_output=True, text=True, timeout=600)
    if completed.returncode != 0:
        print("the Hermes call failed:", (completed.stderr or completed.stdout)[-400:], file=sys.stderr)
        return 2
    print("reply:", (completed.stdout or "").strip()[:120])

    after = read_budget(key)
    print(line("AFTER", after))
    return compare(before, after)


if __name__ == "__main__":
    sys.exit(main())
