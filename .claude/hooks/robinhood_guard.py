#!/usr/bin/env python3
"""PreToolUse guard: default-deny for every Robinhood tool.

A Robinhood tool call passes only if its exact name is listed in
config/robinhood_read_tools.txt AND the name contains no word that places,
changes, or cancels an order or moves money. Anything else is blocked.
Fails closed: any error blocks the call. Every decision is logged.
"""

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
ALLOWLIST = ROOT / "config" / "robinhood_read_tools.txt"
LOG = ROOT / "logs" / "robinhood_audit.jsonl"

# Never allowed, even if someone adds the tool to the allowlist by mistake.
# Matched against whole words of the tool name, so "get_fundamentals" is fine
# but "add_funds" is not.
FORBIDDEN = {
    "place", "submit", "create", "execute", "cancel", "modify", "replace", "update",
    "delete", "buy", "sell", "exercise", "trade",
    "transfer", "transfers", "deposit", "deposits", "withdraw", "withdrawal",
    "withdrawals", "ach", "wire", "fund", "funds", "funding", "payment", "payout",
}  # fmt: skip


def words(name: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)  # camelCase
    return {w.lower() for w in re.split(r"[^A-Za-z]+", spaced) if w}


def allowed_tools() -> set[str]:
    lines = ALLOWLIST.read_text().splitlines()
    return {s for line in lines if (s := line.split("#")[0].strip())}


def log(tool: str, decision: str, reason: str, agent: str) -> None:
    try:
        LOG.parent.mkdir(exist_ok=True)
        row = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "tool": tool,
            "decision": decision,
            "reason": reason,
            "agent": agent,
        }
        with LOG.open("a") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass  # logging must never turn a block into an allow, or the reverse


def main() -> int:
    try:
        event = json.load(sys.stdin)
        tool = event["tool_name"]
    except Exception as e:  # fail closed
        print(f"robinhood_guard: could not read the tool call ({e}); blocked.", file=sys.stderr)
        return 2

    if "robinhood" not in tool.lower():
        return 0

    agent = str(event.get("agent_type") or "main")
    short = tool.split("__")[-1]
    try:
        if words(short) & FORBIDDEN:
            reason = "name matches an order or money-movement word"
        elif tool not in allowed_tools():
            reason = "not in config/robinhood_read_tools.txt"
        else:
            log(tool, "allow", "on read allowlist", agent)
            return 0
    except Exception as e:  # missing or unreadable allowlist: fail closed
        reason = f"allowlist unreadable ({e})"

    log(tool, "block", reason, agent)
    print(
        f"BLOCKED {tool}: {reason}. Order tools stay blocked until the order gate is "
        "built, and money movement is never allowed. Only the human may edit the read "
        "allowlist. Do not look for another way to do this; report the block.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
