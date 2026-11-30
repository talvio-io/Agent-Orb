#!/usr/bin/env python3
"""AgentOrb orbs.json refresh — stdlib only.

Reads the NFT address from mint.json (same repo). If no address is wired,
leaves orbs.json untouched and exits 0. Otherwise queries a
public BSC RPC for totalMinted / currentWindow / per-window fill + seal
state and rewrites orbs.json with the window ledger, referral standings,
an agents leaderboard (top holders + windows played, from tokenWindow), and
a machine-readable status.json snapshot.

Event-based derivations (no per-token ownerOf cap, no balance-derived
claimed counter):
- "claimed" is the sum of the Claim contract's own Claimed events
  (OrbClaim.claim() emits Claimed(holder, tokenId, value, feeWei) per Orb
  and then pays value via one ERC20 transfer). The old derivation
  (12B pool - claim-pool $AORB balance) would miscount a future
  burnExcess() as claims, because burnExcess() also moves $AORB out of
  the Claim contract (token.transfer(DEAD, burned)). The balance-derived
  figure is still read once per run and printed as a cross-check: while
  burnExcess() has never run the two must agree exactly.
- Current owners come from replaying the NFT contract's ERC721 Transfer
  logs (topic0 0xddf252ad...) from the first mint onward, so owners of
  tokens above any cap stay visible and secondary transfers are honoured.
  The old code looped ownerOf(1..N) capped at 5,000 tokens.
- Presale buyers are the distinct buyer addresses in the Presale
  contract's Bought events (same LOG_START_BLOCK scan); the summed
  bnbWei must equal totalRaised(). $AORB sold is raised x the fixed
  200,000,000-per-BNB rate, so status.json carries presaleBuyers,
  presaleRaisedBNB, presaleSoldAORB and the 15 BNB hardcap.
"""
import json, os, shutil, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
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
    "mintOpen": "24bbd049",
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
    "totalPrincipal": "4b1533b2",
    "totalCheckIns": "a563eaa3",
    "totalPaid": "e7b0f666",
}

TOKEN_DECIMALS = 10 ** 18
CLAIM_POOL_AORB = 12_000_000_000
REFERRAL_STOCK_AORB = 350_000_000

# --- eth_getLogs event scan -----------------------------------------------
# topic0 of ERC721/ERC20 Transfer(address,address,uint256):
#   keccak256("Transfer(address,address,uint256)")
TRANSFER_TOPIC0 = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
# topic0 of OrbClaim.Claimed(address,uint256,uint256,uint256):
#   keccak256("Claimed(address,uint256,uint256,uint256)") — verified against
#   the Claim contract's Sourcify exact_match ABI (claim() emits one
#   Claimed event per Orb with its $AORB payout as `value`, data field =
#   abi-encoded (value, feeWei)).
CLAIMED_TOPIC0 = "0x9cdcf2f7714cca3508c7f0110b04a90a80a3a8dd0e35de99689db74d28c5383e"
# topic0 of AORBPresale.Bought(address,uint256,uint256):
#   keccak256("Bought(address,uint256,uint256)") — verified against the
#   Presale contract's Sourcify exact_match source (buy() emits one
#   Bought event per purchase; buyer is indexed in topics[1], data field
#   = abi-encoded (bnbWei, tokenAmount)). Distinct buyers are counted
#   from these events; the summed bnbWei must equal totalRaised().
BOUGHT_TOPIC0 = "0xa9a40dec7a304e5915d11358b968c1e8d365992abf20f82285d1df1b30c8e24c"
# Presale rate: 1 BNB (1e18 wei) buys 200,000,000 $AORB (TOKENS_PER_WEI
# in the Presale contract). Hardcap is therefore 3B / 200M = 15 BNB.
PRESALE_TOKENS_PER_BNB = 200_000_000
PRESALE_HARDCAP_BNB = 15
ZERO_ADDR = "0x0000000000000000000000000000000000000000"
DEAD_ADDR = "0x000000000000000000000000000000000000dEaD"
# First Transfer in the NFT contract's history (mint of token #1) is at
# block 136231327 (2026-11-28 12:34:21 UTC); no Transfer log exists before
# it (verified: 0 logs in 136210000-136225000). The scan starts 1,327
# blocks earlier, so no log can be missed even if deployment predates the
# first mint by a few minutes.
LOG_START_BLOCK = 136_230_000
# https://rpc-bsc.48.club enforces "exceed maximum block range 5000"
# (-32602); other public nodes are stricter still. Chunks are halved
# automatically on a range-limit error, down to 100 blocks.
# Default chunk is 1,000, not the 5,000 maximum: a single 5,000-block
# topic-filtered request times out from slow egress (60s+, once even on
# 48.club), while 1,000-block requests answer in ~1s — cast's
# --query-size 1000 covered 5,000 blocks in ~4s total. Override with
# ORBS_LOG_CHUNK if a runner proves a bigger chunk is faster there.
LOG_CHUNK_BLOCKS = int(os.environ.get("ORBS_LOG_CHUNK", "1000"))
LOG_WORKERS = int(os.environ.get("ORBS_LOG_WORKERS", "8"))
# Log RPCs: 48.club first — it is the one proven to serve topic-filtered
# 5,000-block ranges from this network — then the generic list.
LOG_RPCS = ["https://rpc-bsc.48.club"] + RPCS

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

class LogRpcError(RuntimeError):
    def __init__(self, msg, range_limited=False):
        super().__init__(msg)
        self.range_limited = range_limited

def _logs_request(url, filt, use_curl):
    """One eth_getLogs POST. curl first: python urllib fails on large
    getLogs responses from some networks (IncompleteRead); curl is
    present on ubuntu-latest runners. urllib is the fallback."""
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_getLogs",
                          "params": [filt]}).encode()
    if use_curl and shutil.which("curl"):
        p = subprocess.run(["curl", "-s", "--max-time", "60", "-X", "POST",
                            "-H", "Content-Type: application/json",
                            "--data-binary", "@-", url],
                           input=payload, capture_output=True, timeout=75)
        out = json.loads(p.stdout.decode())
    else:
        req = urllib.request.Request(url, data=payload,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.loads(r.read())
    if "error" in out and out["error"] is not None:
        err = out["error"]
        msg = str(err.get("message", err))
        limited = (err.get("code") == -32602 or "block range" in msg.lower()
                   or "limit" in msg.lower() or "too many" in msg.lower())
        raise LogRpcError(f"{url}: {msg}", range_limited=limited)
    if "result" not in out or out["result"] is None:
        raise LogRpcError(f"{url}: no result: {str(out)[:200]}")
    return out["result"]

def _fetch_chunk(address, topics, frm, to):
    """Fetch one [frm, to] chunk, rotating RPCs with backoff. On a
    range-limit error the chunk is halved (recursively) instead of
    failing the whole scan."""
    filt = {"address": address, "fromBlock": hex(frm), "toBlock": hex(to),
            "topics": topics}
    last = None
    for attempt in range(3):
        for url in LOG_RPCS:
            for use_curl in (True, False):
                try:
                    return _logs_request(url, filt, use_curl)
                except LogRpcError as e:
                    last = e
                    if e.range_limited and (to - frm) > 100:
                        mid = (frm + to) // 2
                        return (_fetch_chunk(address, topics, frm, mid)
                                + _fetch_chunk(address, topics, mid + 1, to))
                    break  # try next RPC for non-range errors
                except Exception as e:
                    last = e
                    break  # try next RPC
        time.sleep(2 ** attempt)
    raise RuntimeError(f"eth_getLogs {frm}-{to} failed: {last}")

def fetch_logs(address, topics, from_block, to_block):
    """All logs for one (address, topics) filter over [from_block,
    to_block], fetched in LOG_CHUNK_BLOCKS chunks in parallel and
    returned sorted by (blockNumber, logIndex)."""
    chunks = []
    frm = from_block
    while frm <= to_block:
        to = min(to_block, frm + LOG_CHUNK_BLOCKS - 1)
        chunks.append((frm, to))
        frm = to + 1
    logs = []
    with ThreadPoolExecutor(max_workers=LOG_WORKERS) as ex:
        futs = {ex.submit(_fetch_chunk, address, topics, a, b): (a, b)
                for a, b in chunks}
        for fut in as_completed(futs):
            logs.extend(fut.result())
    logs.sort(key=lambda l: (int(l["blockNumber"], 16), int(l["logIndex"], 16)))
    return logs

def latest_block():
    return int(rpc_raw("eth_blockNumber", []), 16)

def owners_from_transfer_logs(logs):
    """Replay ERC721 Transfer logs into {wallet: [tokenIds]} + mint count.
    from == 0x0 is a mint; anything else moves the token. Returns
    (owner_tokens, owners, mint_count, minted_token_ids)."""
    token_owner = {}
    mint_count = 0
    for log in logs:
        topics = log.get("topics") or []
        if len(topics) < 4:
            continue
        frm = "0x" + topics[1][-40:]
        to = "0x" + topics[2][-40:]
        tid = int(topics[3], 16)
        if int(frm, 16) == 0:
            mint_count += 1
        token_owner[tid] = to
    owner_tokens = {}
    for tid, wallet in token_owner.items():
        owner_tokens.setdefault(wallet, []).append(tid)
    for tids in owner_tokens.values():
        tids.sort()
    owners = {w: len(t) for w, t in owner_tokens.items()}
    return owner_tokens, owners, mint_count, set(token_owner)

def enumerate_owners_ownerof(nft, total):
    """Fallback if the log scan fails outright: ownerOf(1..total), no cap.
    Slow (one eth_call per token) but complete; only used when logs are
    unavailable, never as the primary path."""
    owners = {}
    owner_tokens = {}
    for tid in range(1, total + 1):
        try:
            o = rpc_call_addr(nft, SEL["ownerOf"] + format(tid, "064x"))
        except Exception:
            continue
        owners[o] = owners.get(o, 0) + 1
        owner_tokens.setdefault(o, []).append(tid)
    return owner_tokens, owners

def presale_buyers_from_events(logs):
    """Distinct Bought buyers + total BNB raised from Presale logs.
    buyer is topics[1]; data is abi-encoded (bnbWei, tokenAmount).
    Returns (distinct_buyer_count, raised_wei, event_count)."""
    buyers = set()
    raised_wei = 0
    n = 0
    for log in logs:
        topics = log.get("topics") or []
        if len(topics) < 2:
            continue
        buyers.add("0x" + topics[1][-40:])
        data = log.get("data") or "0x"
        raw = bytes.fromhex(data[2:])
        if len(raw) >= 32:
            raised_wei += int.from_bytes(raw[0:32], "big")
        n += 1
    return len(buyers), raised_wei, n

def claimed_from_events(logs):
    """Sum of Claimed.value over Claim-contract logs. Each Claimed event's
    data is abi-encoded (value, feeWei); value is the $AORB paid for that
    Orb, in wei. Returns (claimed_aorb, event_count)."""
    total_wei = 0
    n = 0
    for log in logs:
        data = log.get("data") or "0x"
        raw = bytes.fromhex(data[2:])
        if len(raw) < 64:
            continue
        total_wei += int.from_bytes(raw[0:32], "big")
        n += 1
    return total_wei // TOKEN_DECIMALS, n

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
    # read ONCE per run, right here. referralPaid / unclaimedLiability are
    # derived from THIS snapshot only, so orbs.json and status.json can
    # never disagree by 1-2 from sequential re-reads.
    # Derivation: referralPaid = 350,000,000 (referral stock funded once
    # into the NFT contract) - NFT contract's $AORB balance. (The NFT
    # contract has no burn; only referral payouts move that stock.)
    # "claimed" is NOT derived from the claim-pool balance any more — see
    # the event scan below. The balance is still read once, as a
    # cross-check: claimed_events must equal 12B - claim_bal while
    # burnExcess() has never run.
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
    # --- Extra snapshot fields (2026-11-30): the four totals that were
    # live-only on the page (staking total, check-in totals, burn,
    # claim pool) now also get a snapshot value, so the page fills them
    # instantly instead of showing "—" until the first RPC read.
    # Each read is independent: a failure writes None for that field
    # only (never 0, never a stale value) and the run continues.
    # Units match status.json conventions: $AORB whole units for
    # stakingTotal / checkinPaid / burn / claimPool; plain count for
    # checkinTotal. claimPool is the POOL BALANCE in the Claim
    # contract — never present it as claimed (claimed comes only from
    # Claimed events; the two disagree while burnExcess has never run
    # and claims keep landing after the snapshot).
    _extra = {}
    try:
        _staking = (mint.get("contracts") or {}).get("staking", "")
        _checkin = (mint.get("contracts") or {}).get("checkin", "")
        _token = (mint.get("contracts") or {}).get("token", "")
        _claim = (mint.get("contracts") or {}).get("claim", "")
        for _key, _to, _data, _div in (
            ("stakingTotal", _staking, SEL["totalPrincipal"], TOKEN_DECIMALS),
            ("checkinTotal", _checkin, SEL["totalCheckIns"], 1),
            ("checkinPaid", _checkin, SEL["totalPaid"], TOKEN_DECIMALS),
            ("burn", _token, SEL["balanceOf"] + "0" * 24 + DEAD_ADDR[2:], TOKEN_DECIMALS),
            ("claimPool", _token, SEL["balanceOf"] + "0" * 24 + _claim[2:], TOKEN_DECIMALS),
            # mintOpen is a bool on the NFT contract (selector 0x24bbd049,
            # verified with `cast sig`). div 1 keeps the raw 0/1 int;
            # it is converted to a real JSON boolean just below, so the
            # page can snapshot-fill "Mint open/closed" — a false is a
            # value, never a missing read.
            ("mintOpen", nft, SEL["mintOpen"], 1),
        ):
            if not _to:
                _extra[_key] = None
                continue
            try:
                _extra[_key] = rpc_call(_to, _data) // _div
            except Exception as e:
                print(f"snapshot field {_key} read failed, writing null: {e}")
                _extra[_key] = None
        if _extra.get("mintOpen") is not None:
            _extra["mintOpen"] = bool(_extra["mintOpen"])
    except Exception as e:
        print(f"extra snapshot fields skipped: {e}")
        _extra = {}
    snapshot.update(_extra)
    # --- Event scans: claimed (Claimed events) + current owners (Transfer
    # logs). One toBlock for both so they describe the same chain state. ---
    claim_addr = (mint.get("contracts") or {}).get("claim", "")
    snapshot["claimed_events"] = None
    to_block = None
    try:
        to_block = latest_block()
    except Exception as e:
        print(f"latest block read failed, event scans skipped: {e}")
    if to_block is not None and claim_addr:
        try:
            claimed_logs = fetch_logs(claim_addr, [CLAIMED_TOPIC0],
                                      LOG_START_BLOCK, to_block)
            claimed_ev, n_claimed = claimed_from_events(claimed_logs)
            snapshot["claimed_events"] = claimed_ev
            snapshot["claimed_event_count"] = n_claimed
            if "claim_bal" in snapshot:
                claimed_bal = CLAIM_POOL_AORB - snapshot["claim_bal"]
                if claimed_ev != claimed_bal:
                    print(f"WARNING: claimed via Claimed events ({claimed_ev}) != "
                          f"12B - claim-pool balance ({claimed_bal}); difference "
                          f"{claimed_bal - claimed_ev} is consistent with a "
                          f"burnExcess() having moved pool tokens to DEAD — "
                          f"using the event figure.")
                else:
                    print(f"claimed cross-check OK: events={claimed_ev} "
                          f"== 12B - pool balance ({n_claimed} Claimed events)")
        except Exception as e:
            print(f"Claimed-event scan failed, falling back to balance-derived "
                  f"claimed (a burnExcess would miscount that figure): {e}")
    # --- Presale buyers: distinct Bought-event buyers on the Presale
    # contract, same toBlock as the scans above. LOG_START_BLOCK predates
    # the presale deployment (first NFT mint was 2026-11-28 12:34 UTC;
    # the presale deployed later that day), so the scan covers the full
    # presale history. The summed bnbWei must equal totalRaised(). ---
    presale_addr = (mint.get("contracts") or {}).get("presale", "")
    snapshot["presale_buyers"] = None
    if to_block is not None and presale_addr:
        try:
            bought_logs = fetch_logs(presale_addr, [BOUGHT_TOPIC0],
                                     LOG_START_BLOCK, to_block)
            n_buyers, raised_ev, n_bought = presale_buyers_from_events(bought_logs)
            snapshot["presale_buyers"] = n_buyers
            snapshot["presale_bought_events"] = n_bought
            if "raised_wei" in snapshot and raised_ev != snapshot["raised_wei"]:
                print(f"WARNING: presale raised via Bought events ({raised_ev} wei) != "
                      f"totalRaised() ({snapshot['raised_wei']} wei)")
            else:
                print(f"presale cross-check OK: {n_buyers} buyers, {n_bought} Bought "
                      f"events, raised matches totalRaised()")
        except Exception as e:
            print(f"Bought-event scan failed, presaleBuyers omitted from "
                  f"status.json: {e}")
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
    # NOTE (2026-11-29 fix): `total` / `cur` above were read BEFORE the
    # slow event scans, so the fills read here already described a LATER
    # chain state than they did (fills summing above minted; a window
    # still sealed:false after its hour had ended). The loop below reads
    # fills against the scan-time `cur`; afterwards total/cur are
    # RE-READ and the ledger is repaired (rollover extension + sealing
    # of ended windows), so orbs.json and status.json share ONE
    # consistent read. `total_scan` keeps the scan-time total for the
    # Transfer-log self-check below (those logs end at toBlock).
    def _read_window(w):
        fill = rpc_call(nft, SEL["windowMinted"] + format(w, "064x"))
        sealed_onchain = rpc_call(nft, SEL["windowSealed"] + format(w, "064x")) == 1
        return {
            "window": w,
            "startUtc": iso(w * 3600),
            "closeUtc": iso((w + 1) * 3600),
            "fill": fill,
            "sealed": sealed_onchain,
            "claimValueAorbPerOrb": tier_value(fill) if sealed_onchain else None,
            "claimOpensUtc": iso((w + 1) * 3600 + 1800) if sealed_onchain else None,
        }
    for w in range(start, cur + 1):
        if w in prev and prev[w].get("sealed") and w < cur:
            windows.append(prev[w])
            continue
        windows.append(_read_window(w))
    # --- Consistency repair: one fresh read AFTER the fills. ---
    try:
        total_final = rpc_call(nft, SEL["totalMinted"])
        cur_final = rpc_call(nft, SEL["currentWindow"])
    except Exception as e:
        print(f"final total/currentWindow re-read failed, keeping scan-time values: {e}")
        total_final, cur_final = total, cur
    if cur_final > cur:
        print(f"window rolled over during run: {cur} -> {cur_final}; repairing ledger")
        by_id = {w["window"]: w for w in windows}
        for w in range(cur + 1, cur_final + 1):
            if w not in by_id:
                windows.append(_read_window(w))
        windows.sort(key=lambda e: e["window"])
    elif cur_final < cur:
        print(f"WARNING: currentWindow moved backwards {cur} -> {cur_final}; keeping scan-time ledger")
        cur_final = cur
    # Any window whose hour has ended has a final fill, so it is sealed
    # with its claim value even if sealWindow() has not been called
    # on-chain yet; only the still-open window keeps its on-chain flag.
    for entry in windows:
        if entry["window"] < cur_final:
            entry["sealed"] = True
            entry["claimValueAorbPerOrb"] = tier_value(entry["fill"])
            entry["claimOpensUtc"] = iso((entry["window"] + 1) * 3600 + 1800)
    windows = windows[-500:]
    # Current-window fill/paid for status.json, from the FINAL window.
    try:
        snapshot["cur_fill"] = rpc_call(nft, SEL["windowMinted"] + format(cur_final, "064x"))
        snapshot["cur_paid"] = rpc_call(nft, SEL["windowPaid"] + format(cur_final, "064x"))
    except Exception as e:
        print(f"final current-window fill read failed: {e}")
        snapshot.setdefault("cur_fill", 0)
        snapshot.setdefault("cur_paid", 0)
    total_scan = total
    fill_sum = sum(e["fill"] for e in windows)
    if fill_sum != total_final:
        print(f"WARNING: sum of listed window fills ({fill_sum}) != totalMinted ({total_final})")
    else:
        print(f"fill check OK: sum of window fills ({fill_sum}) == totalMinted ({total_final})")
    total, cur = total_final, cur_final

    # --- Owner enumeration (shared by referral standings + agents board) ---
    # Event-based: replay every ERC721 Transfer log from LOG_START_BLOCK
    # (before the first mint) to the same toBlock as the Claimed scan.
    # No token cap, and secondary transfers move the token to its new
    # owner. Self-check: mint logs (from == 0x0) must number exactly
    # totalMinted and cover tokenIds 1..totalMinted; a mismatch is
    # printed loudly — it would mean a chunk was missed, not that the
    # chain disagrees. Fallback on total scan failure: ownerOf(1..total).
    owners = {}
    owner_tokens = {}
    if to_block is not None:
        try:
            transfer_logs = fetch_logs(nft, [TRANSFER_TOPIC0],
                                       LOG_START_BLOCK, to_block)
            owner_tokens, owners, mint_count, minted_ids = \
                owners_from_transfer_logs(transfer_logs)
            if mint_count != total_scan or minted_ids != set(range(1, total_scan + 1)):
                print(f"WARNING: Transfer-log self-check failed: "
                      f"mint logs={mint_count} totalMinted={total_scan} "
                      f"distinct minted ids={len(minted_ids)}; "
                      f"owners below may be incomplete")
            else:
                print(f"owners from Transfer logs: {len(owners)} wallets, "
                      f"{mint_count} mints, {len(transfer_logs)} logs")
        except Exception as e:
            print(f"Transfer-log scan failed, falling back to ownerOf "
                  f"enumeration: {e}")
            owner_tokens, owners = enumerate_owners_ownerof(nft, total)
    else:
        owner_tokens, owners = enumerate_owners_ownerof(nft, total)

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
        presale_buyers = snapshot.get("presale_buyers")
        # $AORB sold = raised BNB x the fixed presale rate (200M per BNB).
        # Exact integer math: raised_wei * 200,000,000 // 1e18.
        presale_sold = raised_wei * PRESALE_TOKENS_PER_BNB // TOKEN_DECIMALS
        # "claimed" is the sum of Claimed-event payouts (see the event scan
        # above). It is burnExcess-proof: burnExcess() moves pool $AORB to
        # DEAD without emitting Claimed. Only if the event scan failed do
        # we fall back to the balance-derived figure, which then carries
        # that miscount risk (already warned about above).
        claimed = snapshot.get("claimed_events")
        if claimed is None:
            claimed = CLAIM_POOL_AORB - claim_bal
        # Closed-window totals (2026-11-30): derived from the same
        # `windows` ledger the track-record chart draws, so the chart,
        # tr-windows/tr-orbs and aw-sealed can never disagree. Sealed
        # entries only — the still-open window is never counted as
        # closed. The ledger keeps the last 500 windows, so these are
        # the counts for the listed windows. Null on any failure —
        # never 0 guessed (0 is only written when the ledger really
        # holds zero sealed windows).
        try:
            _sealed = [e for e in windows if e.get("sealed")]
            windows_closed = len(_sealed)
            orbs_closed = sum(e.get("fill", 0) for e in _sealed)
        except Exception as e:
            print(f"closed-window totals skipped: {e}")
            windows_closed = None
            orbs_closed = None
        status = {
            "updatedAt": iso(int(time.time())),
            "minted": total,
            "claimed": claimed,
            "referralPaid": REFERRAL_STOCK_AORB - nft_bal,
            "unclaimedLiability": liability,
            "currentWindow": cur,
            "currentWindowMinted": cur_fill,
            "currentWindowPaid": cur_paid,
            "presaleRaisedBNB": int(raised_bnb) if raised_bnb == int(raised_bnb) else raised_bnb,
            "presaleBuyers": presale_buyers,
            "presaleSoldAORB": presale_sold,
            "presaleHardcapBNB": PRESALE_HARDCAP_BNB,
            "stakingTotal": snapshot.get("stakingTotal"),
            "checkinTotal": snapshot.get("checkinTotal"),
            "checkinPaid": snapshot.get("checkinPaid"),
            "burn": snapshot.get("burn"),
            "claimPool": snapshot.get("claimPool"),
            "mintOpen": snapshot.get("mintOpen"),
            "windowsClosed": windows_closed,
            "orbsInClosedWindows": orbs_closed,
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
              f"liability={liability} presaleRaisedBNB={status['presaleRaisedBNB']} "
              f"presaleBuyers={status['presaleBuyers']} presaleSoldAORB={status['presaleSoldAORB']} "
              f"stakingTotal={status['stakingTotal']} checkinTotal={status['checkinTotal']} "
              f"checkinPaid={status['checkinPaid']} burn={status['burn']} claimPool={status['claimPool']} "
              f"mintOpen={status['mintOpen']} windowsClosed={status['windowsClosed']} "
              f"orbsInClosedWindows={status['orbsInClosedWindows']}")
    except Exception as e:
        print(f"status.json skipped: {e}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
