#!/usr/bin/env python3
"""AgentOrb orbs.json refresh — stdlib only.

Reads the NFT address from mint.json (same repo). If no address is wired
(pre-launch), leaves orbs.json untouched and exits 0. Otherwise queries a
public BSC RPC for totalMinted / currentWindow / per-window fill + seal
state and rewrites orbs.json with the window ledger.
"""
import json, os, sys, time, urllib.request
from datetime import datetime, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# Repo placement is .github/scripts/refresh_orbs.py -> repo root is 2 up.
# Local placement next to mint.json also works.
if os.path.basename(SCRIPT_DIR) == "scripts":
    SITE = os.path.dirname(os.path.dirname(SCRIPT_DIR))
else:
    SITE = SCRIPT_DIR
MINT_JSON = os.path.join(SITE, "mint.json")
ORBS_JSON = os.path.join(SITE, "orbs.json")
RPCS = ["https://bsc-dataseed.binance.org", "https://bsc-dataseed1.defibit.io", "https://bsc.publicnode.com"]

SEL = {
    "totalMinted": "a2309ff8",
    "currentWindow": "ba0bafb4",
    "windowMinted": "ddb13af2",
    "windowSealed": "fd1d6a35",
    "ownerOf": "6352211e",
    "referralCount": "db74559b",
}

def rpc_call_addr(to, data):
    """eth_call returning an address (last 20 bytes of the result)."""
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_call",
                          "params": [{"to": to, "data": "0x" + data}, "latest"]}).encode()
    last = None
    for url in RPCS:
        try:
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                out = json.loads(r.read())
            if "result" in out and out["result"] not in (None, "0x"):
                return "0x" + out["result"][-40:]
            last = out
        except Exception as e:
            last = e
    raise RuntimeError(f"eth_call addr failed: {last}")

def rpc_call(to, data):
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_call",
                          "params": [{"to": to, "data": "0x" + data}, "latest"]}).encode()
    last = None
    for url in RPCS:
        try:
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                out = json.loads(r.read())
            if "result" in out and out["result"] not in (None, "0x"):
                return int(out["result"], 16)
            last = out
        except Exception as e:
            last = e
    raise RuntimeError(f"eth_call failed: {last}")

def tier_value(fill):
    if fill <= 103: return 10_000
    if fill <= 107: return 30_000
    if fill <= 109: return 60_000
    return 110_000

def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def main():
    mint = json.load(open(MINT_JSON))
    nft = (mint.get("contracts") or {}).get("nft", "")
    if not nft:
        print("pre-launch: no NFT address in mint.json — orbs.json left as stub")
        return 0
    total = rpc_call(nft, SEL["totalMinted"])
    cur = rpc_call(nft, SEL["currentWindow"])
    prev = {}
    if os.path.exists(ORBS_JSON):
        try:
            prev = {w["window"]: w for w in json.load(open(ORBS_JSON)).get("windows", [])}
        except Exception:
            prev = {}
    windows = []
    start = min(prev) if prev else max(0, cur - 1)
    for w in range(start, cur + 1):
        if w in prev and prev[w].get("sealed") and w < cur:
            windows.append(prev[w])
            continue
        fill = rpc_call(nft, SEL["windowMinted"] + format(w, "064x"))
        sealed = rpc_call(nft, SEL["windowSealed"] + format(w, "064x")) == 1
        windows.append({
            "window": w,
            "startUtc": iso(w * 3600),
            "closeUtc": iso((w + 1) * 3600),
            "fill": fill,
            "sealed": sealed,
            "claimValueAorbPerOrb": tier_value(fill) if sealed else None,
            "claimOpensUtc": iso((w + 1) * 3600 + 1800) if sealed else None,
        })
    windows = windows[-500:]

    # --- Referral standings (contest + leaderboard data) ---
    # Enumerate owners via ownerOf(1..totalMinted), count Orbs per owner,
    # read referralCount(owner) per unique owner. Weekly delta uses a
    # baseline persisted in orbs.json itself, reset each ISO week.
    referrals = {"week": None, "standings": []}
    try:
        prev_doc = {}
        if os.path.exists(ORBS_JSON):
            prev_doc = json.load(open(ORBS_JSON))
        owners = {}
        for tid in range(1, min(total, 5000) + 1):
            try:
                o = rpc_call_addr(nft, SEL["ownerOf"] + format(tid, "064x"))
            except Exception:
                continue
            owners[o] = owners.get(o, 0) + 1
        counts = {}
        for o in owners:
            try:
                counts[o] = rpc_call(nft, SEL["referralCount"] + "0" * 24 + o[2:])
            except Exception:
                counts[o] = 0
        now = datetime.now(timezone.utc)
        week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
        prev_ref = prev_doc.get("referrals") or {}
        baseline = prev_ref.get("baseline") or {}
        if prev_ref.get("week") != week:
            baseline = dict(counts)
        standings = []
        for o, c in counts.items():
            standings.append({
                "wallet": o,
                "invitees": c,
                "weeklyInvitees": max(0, c - int(baseline.get(o, 0))),
                "orbs": owners.get(o, 0),
            })
        standings = [s for s in standings if s["invitees"] > 0]
        standings.sort(key=lambda s: (-s["weeklyInvitees"], -s["invitees"], s["wallet"]))
        referrals = {"week": week, "baseline": baseline, "standings": standings[:25]}
    except Exception as e:
        print(f"referral standings skipped: {e}")

    data = {
        "project": "AgentOrb",
        "token": "AORB",
        "chain": "BNB Chain",
        "chainId": 56,
        "status": "live",
        "note": "Auto-refreshed after every hourly window. Fill is the window's mint count at seal; claimValueAorbPerOrb is locked at seal.",
        "contracts": mint.get("contracts", {}),
        "supply": {"total": 100000, "minted": total},
        "currentWindow": cur,
        "windows": windows,
        "referrals": referrals,
        "updatedAt": iso(int(time.time())),
    }
    with open(ORBS_JSON, "w") as f:
        json.dump(data, f, indent=2)
    print(f"orbs.json refreshed: minted={total} window={cur} windows listed={len(windows)}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
