#!/usr/bin/env python3
"""AgentOrb orbs.json refresh — stdlib only.

Reads the NFT address from mint.json (same repo). If no address is wired,
leaves orbs.json untouched and exits 0. Otherwise queries a
public BSC RPC for totalMinted / currentWindow / per-window fill + seal
state and rewrites orbs.json with the window ledger, referral standings,
an agents leaderboard (top holders + windows played, from tokenWindow), and
a machine-readable status.json snapshot.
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
STATUS_JSON = os.path.join(SITE, "status.json")
RPCS = ["https://bsc-dataseed.binance.org", "https://bsc-dataseed1.defibit.io",
        "https://bsc-dataseed1.bnbchain.org", "https://bsc.publicnode.com"]

SEL = {
    "totalMinted": "a2309ff8",
    "currentWindow": "ba0bafb4",
    "windowMinted": "ddb13af2",
    "windowPaid": "2caa0787",
    "windowSealed": "fd1d6a35",
    "ownerOf": "6352211e",
    "tokenWindow": "599b7624",
    "referralCount": "db74559b",
    "balanceOf": "70a08231",
    "totalUnclaimedLiability": "cb27cd3d",
    "totalRaised": "c5c4744c",
}

TOKEN_DECIMALS = 10 ** 18
CLAIM_POOL_AORB = 12_000_000_000
REFERRAL_STOCK_AORB = 350_000_000

def rpc_raw(method, params):
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                          "params": params}).encode()
    last = None
    for url in RPCS:
        try:
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                out = json.loads(r.read())
            if "result" in out and out["result"] is not None:
                return out["result"]
            last = out
        except Exception as e:
            last = e
    raise RuntimeError(f"{method} failed: {last}")

def rpc_call_addr(to, data):
    """eth_call returning an address (last 20 bytes of the result)."""
    res = rpc_raw("eth_call", [{"to": to, "data": "0x" + data}, "latest"])
    if res in (None, "0x"):
        raise RuntimeError("eth_call addr: empty result")
    return "0x" + res[-40:]

def rpc_call(to, data):
    res = rpc_raw("eth_call", [{"to": to, "data": "0x" + data}, "latest"])
    if res in (None, "0x"):
        raise RuntimeError("eth_call: empty result")
    return int(res, 16)

def tier_value(fill):
    if fill <= 103: return 10_000
    if fill <= 107: return 30_000
    if fill <= 109: return 60_000
    return 110_000

def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def windows_played_by_wallet(nft, owner_tokens):
    """Per wallet, the set of distinct windows its held Orbs were minted
    in, read from the NFT's on-chain tokenWindow(tokenId) mapping.
    (Public BSC RPCs reject eth_getLogs, so mint-log scanning is not an
    option; tokenWindow is the contract's own record. There is no
    marketplace for this NFT, so holders are the minters in practice.)
    Raises on RPC failure so the caller can omit the field instead."""
    played = {}
    for wallet, tids in owner_tokens.items():
        ws = set()
        for tid in tids:
            ws.add(rpc_call(nft, SEL["tokenWindow"] + format(tid, "064x")))
        played[wallet] = ws
    return played

def main():
    mint = json.load(open(MINT_JSON))
    contracts = mint.get("contracts") or {}
    nft = contracts.get("nft", "")
    if not nft:
        print("no NFT address in mint.json — orbs.json left as stub")
        return 0
    total = rpc_call(nft, SEL["totalMinted"])
    cur = rpc_call(nft, SEL["currentWindow"])
    # Single snapshot for the status.json derivations below: claim-pool
    # balance, NFT balance, unclaimed liability and presale raised are each
    # read ONCE per run, right here. claimed / referralPaid /
    # unclaimedLiability are derived from THIS snapshot only, so orbs.json
    # and status.json can never disagree by 1-2 from sequential re-reads.
    # Derivation: claimed = 12,000,000,000 (claim pool) - claim contract's
    # $AORB balance; referralPaid = 350,000,000 (referral stock funded once
    # into the NFT contract) - NFT contract's $AORB balance.
    snapshot = {}
    try:
        _token = (mint.get("contracts") or {}).get("token", "")
        _claim = (mint.get("contracts") or {}).get("claim", "")
        _presale = (mint.get("contracts") or {}).get("presale", "")
        if _token and _claim and _presale:
            snapshot["claim_bal"] = rpc_call(_token, SEL["balanceOf"] + "0" * 24 + _claim[2:]) // TOKEN_DECIMALS
            snapshot["nft_bal"] = rpc_call(_token, SEL["balanceOf"] + "0" * 24 + nft[2:]) // TOKEN_DECIMALS
            snapshot["liability"] = rpc_call(_claim, SEL["totalUnclaimedLiability"]) // TOKEN_DECIMALS
            snapshot["raised_wei"] = rpc_call(_presale, SEL["totalRaised"])
    except Exception as e:
        print(f"status snapshot read failed: {e}")
        snapshot = {}
    prev = {}
    if os.path.exists(ORBS_JSON):
        try:
            prev = {w["window"]: w for w in json.load(open(ORBS_JSON)).get("windows", [])}
        except Exception:
            prev = {}
    windows = []
    # Backfill from the FIRST minted token's window (tokenWindow(1)): the
    # script used to start at the earliest window in the previous orbs.json,
    # so windows minted before its first run (e.g. window 498852, 9 mints)
    # were never listed and supply.minted exceeded the sum of listed fills.
    first_window = None
    if total >= 1:
        try:
            first_window = rpc_call(nft, SEL["tokenWindow"] + format(1, "064x"))
        except Exception as e:
            print(f"tokenWindow(1) read failed, backfill start unknown: {e}")
    start = first_window if first_window is not None else (min(prev) if prev else max(0, cur - 1))
    for w in range(start, cur + 1):
        if w in prev and prev[w].get("sealed") and w < cur:
            windows.append(prev[w])
            continue
        fill = rpc_call(nft, SEL["windowMinted"] + format(w, "064x"))
        if w == cur:
            snapshot["cur_fill"] = fill
            try:
                snapshot["cur_paid"] = rpc_call(nft, SEL["windowPaid"] + format(w, "064x"))
            except Exception:
                snapshot["cur_paid"] = 0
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

    # --- Owner enumeration (shared by referral standings + agents board) ---
    owners = {}
    owner_tokens = {}
    # KNOWN LIMITATION: owner enumeration is capped at the first 5,000
    # tokens (public RPCs cannot scan mint logs, and per-token ownerOf calls
    # do not scale). Once totalMinted passes 5,000, owners of tokens >5000
    # vanish from the referral standings and agents board until this is
    # replaced with an indexer/log-based enumeration.
    for tid in range(1, min(total, 5000) + 1):
        try:
            o = rpc_call_addr(nft, SEL["ownerOf"] + format(tid, "064x"))
        except Exception:
            continue
        owners[o] = owners.get(o, 0) + 1
        owner_tokens.setdefault(o, []).append(tid)

    # --- Referral standings (contest + leaderboard data) ---
    # Read referralCount(owner) per unique owner. Weekly delta uses a
    # baseline persisted in orbs.json itself, reset each ISO week.
    referrals = {"week": None, "standings": []}
    try:
        prev_doc = {}
        if os.path.exists(ORBS_JSON):
            prev_doc = json.load(open(ORBS_JSON))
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

    # --- Agents board: top holders + windows played (tokenWindow) ---
    agents = {"standings": []}
    try:
        played = {}
        try:
            played = windows_played_by_wallet(nft, owner_tokens)
        except Exception as e:
            print(f"tokenWindow read failed, windowsPlayed omitted: {e}")
        rows = []
        for o, n in owners.items():
            row = {"wallet": o, "orbs": n}
            if played:
                row["windowsPlayed"] = len(played.get(o, set()))
            rows.append(row)
        rows.sort(key=lambda r: (-r["orbs"], -r.get("windowsPlayed", 0), r["wallet"]))
        agents = {"standings": rows[:25]}
    except Exception as e:
        print(f"agents board skipped: {e}")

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
        "agents": agents,
        "updatedAt": iso(int(time.time())),
    }
    with open(ORBS_JSON, "w") as f:
        json.dump(data, f, indent=2)
    print(f"orbs.json refreshed: minted={total} window={cur} windows listed={len(windows)}")

    # --- status.json: compact machine-readable snapshot, all live reads ---
    try:
        token = contracts.get("token", "")
        claim = contracts.get("claim", "")
        presale = contracts.get("presale", "")
        if not (token and claim and presale):
            raise RuntimeError("token/claim/presale missing from mint.json contracts")
        if not snapshot:
            raise RuntimeError("status snapshot reads failed earlier in this run")
        claim_bal = snapshot["claim_bal"]
        nft_bal = snapshot["nft_bal"]
        liability = snapshot["liability"]
        cur_fill = snapshot.get("cur_fill")
        if cur_fill is None:
            cur_fill = rpc_call(nft, SEL["windowMinted"] + format(cur, "064x"))
        cur_paid = snapshot.get("cur_paid", 0)
        raised_wei = snapshot["raised_wei"]
        raised_bnb = raised_wei / TOKEN_DECIMALS
        status = {
            "updatedAt": iso(int(time.time())),
            "minted": total,
            "claimed": CLAIM_POOL_AORB - claim_bal,
            "referralPaid": REFERRAL_STOCK_AORB - nft_bal,
            "unclaimedLiability": liability,
            "currentWindow": cur,
            "currentWindowMinted": cur_fill,
            "currentWindowPaid": cur_paid,
            "presaleRaisedBNB": int(raised_bnb) if raised_bnb == int(raised_bnb) else raised_bnb,
            "totalSupply": 100000,
            "contracts": {
                "token": token,
                "nft": nft,
                "claim": claim,
                "presale": presale,
                "staking": contracts.get("staking", ""),
                "checkin": contracts.get("checkin", ""),
                "prizes": contracts.get("prizes", ""),
            },
        }
        with open(STATUS_JSON, "w") as f:
            json.dump(status, f, indent=2)
        print(f"status.json written: claimed={status['claimed']} referralPaid={status['referralPaid']} "
              f"liability={liability} presaleRaisedBNB={status['presaleRaisedBNB']}")
    except Exception as e:
        print(f"status.json skipped: {e}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
