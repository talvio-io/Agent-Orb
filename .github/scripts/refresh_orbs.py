#!/usr/bin/env python3
"""AgentOrb orbs.json refresh — stdlib only. INCREMENTAL (2026-11-30).

Reads the NFT address from mint.json (same repo). If no address is wired,
leaves orbs.json untouched and exits 0. Otherwise queries a
public BSC RPC for totalMinted / currentWindow / per-window fill + seal
state and rewrites orbs.json with the window ledger, referral standings,
an agents leaderboard (top holders + windows played, from tokenWindow), and
a machine-readable status.json snapshot.

INCREMENTAL SCAN (new in this revision)
---------------------------------------
The previous version replayed the full Transfer/Claimed/Bought log history
(~330k blocks, ~35 min per run) on EVERY run. This version persists its
position and its event-derived aggregates in refresh_state.json (same
directory as this script, committed in the repo) and scans ONLY the blocks
since the last run:

  refresh_state.json: {
    "version": 1,
    "lastBlock": <last block scanned>,
    "updatedAt": "<iso>",
    "claimedWei": <sum of Claimed.value in wei>,
    "claimedEventCount": <n>,
    "presaleRaisedWei": <sum of Bought.bnbWei>,
    "presaleBuyers": [<buyer addresses>],
    "presaleBoughtCount": <n>,
    "mintCount": <n>,
    "tokenOwner": {"<tokenId>": "<wallet>"},   # current owner per token
    "tokenWindow": {"<tokenId>": <window>},    # mint window per token
    "recentJoins": [<last 5 buys, with blockTime>]
  }

Each run: read latest block, fetch the three log filters over
(lastBlock, latest] only, merge the new logs into the cached aggregates,
re-read only the cheap live values (totalMinted, currentWindow, window
fills for the open/recent windows, snapshot balances, referral counts for
current owners in parallel, tokenWindow ONLY for newly minted tokens) and
rewrite orbs.json / status.json / refresh_state.json. A normal hourly run
covers ~1-2k new blocks and finishes in seconds to a few minutes.

FULL-SCAN FALLBACK — the full-chain scan from LOG_START_BLOCK runs ONLY when:
  * refresh_state.json is missing, unreadable, wrong version, or lacks
    lastBlock / the aggregate maps, or lastBlock is ahead of the chain head
    (reorg / corrupt state), or
  * an incremental consistency check fails (see below).
The fallback rebuilds every aggregate from scratch and rewrites the state
file, so the NEXT run is incremental again.

CONSISTENCY CHECKS (kept from the previous version, plus one):
  * mint logs / tokenOwner map must number exactly totalMinted and cover
    tokenIds 1..totalMinted;
  * sum of listed window fills must equal totalMinted;
  * presale Bought-event sum must equal totalRaised();
  * claimed via Claimed events must equal 12B - claim-pool $AORB balance
    (warn-only: a future burnExcess() would legitimately break it, and the
    event figure stays authoritative).
The first three compare the aggregates against totalMinted/totalRaised
pinned AT toBlock (eth_call with a block number), not against a fresh
"latest" read: the aggregates describe the chain exactly at toBlock, and
a "latest" read taken after a long scan already includes newer mints.
On an incremental failure of the first three, the run redoes a full scan
once; if the full scan still disagrees it warns loudly and proceeds with
the fresh full-scan figures (never 0, never a stale value).

On any single live-read failure the affected status.json field is written
as null — never 0 and never a stale value.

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
- status.json also carries "recentJoins": the last 5 Bought events
  (buyer, bnbAmount in BNB, aorbAmount whole $AORB, blockNumber, blockTime
  ISO UTC, txHash), newest first. Block times come from eth_getBlockByNumber
  for the buy blocks only. Only real buys are ever listed.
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
STATE_JSON = os.path.join(SCRIPT_DIR, "refresh_state.json")
STATE_VERSION = 1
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
RECENT_JOINS_KEEP = 5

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
# Parallel eth_call workers (tokenWindow / referralCount / window fills).
# The old code did these sequentially — ~1,600 tokenWindow calls alone
# were a large share of the ~35 min runtime. Override with ORBS_CALL_WORKERS.
CALL_WORKERS = int(os.environ.get("ORBS_CALL_WORKERS", "16"))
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

def rpc_call_block(to, data, block_number):
    """eth_call pinned at one block (hex block number as the block param).
    Used by the consistency checks: the event aggregates describe the
    chain exactly at toBlock, so they must be compared against
    totalMinted/totalRaised AT toBlock — comparing them against a fresh
    "latest" read instead is a race (mints/buys landing during the ~30
    min full scan would look like a scan inconsistency and trigger a
    pointless full rescan on every incremental run)."""
    res = rpc_raw("eth_call", [{"to": to, "data": "0x" + data},
                               hex(block_number)])
    if res in (None, "0x"):
        raise RuntimeError("eth_call @block: empty result")
    return int(res, 16)

def block_timestamp_iso(block_number):
    """Block timestamp for one block, as ISO UTC. Only used for the few
    recent-Joins buy blocks, never for a range."""
    res = rpc_raw("eth_getBlockByNumber", [hex(block_number), False])
    ts = int(res["timestamp"], 16)
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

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
    returned sorted by (blockNumber, logIndex). Empty range -> []."""
    if from_block > to_block:
        return []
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

# --- incremental state ----------------------------------------------------
def empty_state():
    return {
        "version": STATE_VERSION,
        "lastBlock": None,
        "updatedAt": None,
        "claimedWei": 0,
        "claimedEventCount": 0,
        "presaleRaisedWei": 0,
        "presaleBuyers": [],
        "presaleBoughtCount": 0,
        "mintCount": 0,
        "tokenOwner": {},
        "tokenWindow": {},
        "recentJoins": [],
    }

def load_state():
    """Validated incremental state, or None (caller falls back to a full
    scan). Any structural problem -> None, never a half-loaded state."""
    try:
        with open(STATE_JSON) as f:
            st = json.load(f)
    except Exception as e:
        print(f"no usable refresh_state.json ({e}) — full scan fallback")
        return None
    try:
        if st.get("version") != STATE_VERSION:
            print(f"refresh_state.json version {st.get('version')} != {STATE_VERSION} — full scan fallback")
            return None
        if not isinstance(st.get("lastBlock"), int):
            print("refresh_state.json has no lastBlock — full scan fallback")
            return None
        for k in ("tokenOwner", "tokenWindow"):
            if not isinstance(st.get(k), dict):
                print(f"refresh_state.json missing {k} map — full scan fallback")
                return None
        for k in ("claimedWei", "claimedEventCount", "presaleRaisedWei",
                  "presaleBoughtCount", "mintCount"):
            if not isinstance(st.get(k), int):
                print(f"refresh_state.json bad {k} — full scan fallback")
                return None
        if not isinstance(st.get("presaleBuyers"), list):
            print("refresh_state.json bad presaleBuyers — full scan fallback")
            return None
        if not isinstance(st.get("recentJoins"), list):
            st["recentJoins"] = []
        return st
    except Exception as e:
        print(f"refresh_state.json failed validation ({e}) — full scan fallback")
        return None

def save_state(st):
    st["updatedAt"] = datetime.fromtimestamp(time.time(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tmp = STATE_JSON + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=2)
    os.replace(tmp, STATE_JSON)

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

def claimed_from_events(logs):
    """Sum of Claimed.value over Claim-contract logs. Each Claimed event's
    data is abi-encoded (value, feeWei); value is the $AORB paid for that
    Orb, in wei. Returns (claimed_wei, event_count)."""
    total_wei = 0
    n = 0
    for log in logs:
        data = log.get("data") or "0x"
        raw = bytes.fromhex(data[2:])
        if len(raw) < 64:
            continue
        total_wei += int.from_bytes(raw[0:32], "big")
        n += 1
    return total_wei, n

def buys_from_events(logs):
    """Parse Bought logs into buy dicts. buyer is topics[1]; data is
    abi-encoded (bnbWei, tokenAmount). Returns list sorted by
    (blockNumber, logIndex)."""
    buys = []
    for log in logs:
        topics = log.get("topics") or []
        if len(topics) < 2:
            continue
        data = log.get("data") or "0x"
        raw = bytes.fromhex(data[2:])
        if len(raw) < 64:
            continue
        buys.append({
            "buyer": "0x" + topics[1][-40:],
            "bnbWei": int.from_bytes(raw[0:32], "big"),
            "aorbWei": int.from_bytes(raw[32:64], "big"),
            "blockNumber": int(log["blockNumber"], 16),
            "logIndex": int(log["logIndex"], 16),
            "txHash": log.get("transactionHash", ""),
        })
    buys.sort(key=lambda b: (b["blockNumber"], b["logIndex"]))
    return buys

def enrich_joins_with_blocktime(joins):
    """Fill blockTime (ISO UTC) for joins that lack it, via
    eth_getBlockByNumber — one call per distinct block. A failure leaves
    blockTime null for that join (never a guessed time)."""
    by_block = {}
    for j in joins:
        by_block.setdefault(j["blockNumber"], []).append(j)
    for block, js in by_block.items():
        if all(j.get("blockTime") for j in js):
            continue
        try:
            ts = block_timestamp_iso(block)
        except Exception as e:
            print(f"block time read failed for block {block}: {e}")
            ts = None
        for j in js:
            j["blockTime"] = ts
    return joins

def public_join(j):
    """recentJoins entry for status.json / state: full buyer address,
    bnbAmount as a BNB number, aorbAmount whole $AORB, block + time."""
    return {
        "buyer": j["buyer"],
        "bnbAmount": j["bnbWei"] / TOKEN_DECIMALS,
        "aorbAmount": j["aorbWei"] // TOKEN_DECIMALS,
        "blockNumber": j["blockNumber"],
        "blockTime": j.get("blockTime"),
        "txHash": j.get("txHash", ""),
    }

def tier_value(fill):
    if fill <= 103: return 10_000
    if fill <= 107: return 30_000
    if fill <= 109: return 60_000
    return 110_000

def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def read_token_windows_parallel(nft, tids):
    """tokenWindow(tokenId) for many tokens, in parallel. Returns
    {tokenId: window}. A failed token is retried once sequentially and
    then skipped with a warning (its window is re-read on the next run,
    since the state map simply lacks it)."""
    out = {}
    if not tids:
        return out
    def one(tid):
        return tid, rpc_call(nft, SEL["tokenWindow"] + format(tid, "064x"))
    with ThreadPoolExecutor(max_workers=CALL_WORKERS) as ex:
        futs = {ex.submit(one, t): t for t in tids}
        for fut in as_completed(futs):
            try:
                tid, w = fut.result()
                out[tid] = w
            except Exception as e:
                print(f"tokenWindow({futs[fut]}) failed: {e}")
    missing = [t for t in tids if t not in out]
    for tid in missing:
        try:
            out[tid] = rpc_call(nft, SEL["tokenWindow"] + format(tid, "064x"))
        except Exception as e:
            print(f"tokenWindow({tid}) retry failed, skipping: {e}")
    return out

def read_referral_counts_parallel(nft, wallets, prev_counts):
    """referralCount(owner) for many wallets, in parallel. On a per-wallet
    failure the previous run's value is kept when known (never 0 on a
    transient read error), else 0."""
    counts = {}
    if not wallets:
        return counts
    def one(w):
        return w, rpc_call(nft, SEL["referralCount"] + "0" * 24 + w[2:])
    with ThreadPoolExecutor(max_workers=CALL_WORKERS) as ex:
        futs = {ex.submit(one, w): w for w in wallets}
        for fut in as_completed(futs):
            w = futs[fut]
            try:
                _, c = fut.result()
                counts[w] = c
            except Exception as e:
                if w in prev_counts:
                    print(f"referralCount({w}) failed, keeping previous {prev_counts[w]}: {e}")
                    counts[w] = prev_counts[w]
                else:
                    print(f"referralCount({w}) failed, using 0: {e}")
                    counts[w] = 0
    return counts

# --- aggregate building (incremental merge / full rebuild) -----------------
def build_aggregates(nft, claim_addr, presale_addr, to_block, state):
    """Returns (agg, new_token_ids, new_buys).

    Incremental (state is not None): fetch the three log filters over
    (state.lastBlock, to_block] only and merge into the state's cached
    aggregates. new_token_ids are the tokens minted in that range (their
    tokenWindow still needs one parallel read each).
    Full (state is None): replay all three filters from LOG_START_BLOCK
    and build every aggregate from scratch; new_token_ids are ALL minted
    tokens.
    Raises on a log-scan failure so the caller can fall back to the
    ownerOf enumeration for owners (same as the old script)."""
    if state is not None:
        from_block = state["lastBlock"] + 1
        mode = "incremental"
        agg = {
            "claimedWei": state["claimedWei"],
            "claimedEventCount": state["claimedEventCount"],
            "presaleRaisedWei": state["presaleRaisedWei"],
            "presaleBuyers": set(state["presaleBuyers"]),
            "presaleBoughtCount": state["presaleBoughtCount"],
            "mintCount": state["mintCount"],
            # keys arrive as strings from JSON; keep str keys here, the
            # caller converts to int where needed.
            "tokenOwner": dict(state["tokenOwner"]),
            "tokenWindow": {int(k): v for k, v in state["tokenWindow"].items()},
            "recentJoins": [dict(j) for j in state["recentJoins"]],
        }
        # Normalise stored joins to the internal shape (bnbWei/aorbWei).
        for j in agg["recentJoins"]:
            if "bnbWei" not in j:
                j["bnbWei"] = int(round(j["bnbAmount"] * TOKEN_DECIMALS))
            if "aorbWei" not in j:
                j["aorbWei"] = j["aorbAmount"] * TOKEN_DECIMALS
            j.setdefault("logIndex", 0)
    else:
        from_block = LOG_START_BLOCK
        mode = "full"
        agg = {
            "claimedWei": 0,
            "claimedEventCount": 0,
            "presaleRaisedWei": 0,
            "presaleBuyers": set(),
            "presaleBoughtCount": 0,
            "mintCount": 0,
            "tokenOwner": {},
            "tokenWindow": {},
            "recentJoins": [],
        }
    print(f"event scan ({mode}): blocks {from_block}-{to_block}")
    t0 = time.time()
    claimed_logs = fetch_logs(claim_addr, [CLAIMED_TOPIC0], from_block, to_block)
    cw, cn = claimed_from_events(claimed_logs)
    agg["claimedWei"] += cw
    agg["claimedEventCount"] += cn
    bought_logs = fetch_logs(presale_addr, [BOUGHT_TOPIC0], from_block, to_block)
    new_buys = buys_from_events(bought_logs)
    for b in new_buys:
        agg["presaleBuyers"].add(b["buyer"])
        agg["presaleRaisedWei"] += b["bnbWei"]
    agg["presaleBoughtCount"] += len(new_buys)
    transfer_logs = fetch_logs(nft, [TRANSFER_TOPIC0], from_block, to_block)
    new_token_ids = []
    for log in transfer_logs:
        topics = log.get("topics") or []
        if len(topics) < 4:
            continue
        frm = "0x" + topics[1][-40:]
        to = "0x" + topics[2][-40:]
        tid = int(topics[3], 16)
        if int(frm, 16) == 0:
            agg["mintCount"] += 1
            new_token_ids.append(tid)
        agg["tokenOwner"][str(tid)] = to
    print(f"event scan ({mode}) done in {time.time() - t0:.1f}s: "
          f"{len(claimed_logs)} Claimed, {len(bought_logs)} Bought, "
          f"{len(transfer_logs)} Transfer, {len(new_token_ids)} new mints")
    # recentJoins: merge new buys into the stored last-5, keep the newest 5.
    merged = list(agg["recentJoins"]) + [
        {"buyer": b["buyer"], "bnbWei": b["bnbWei"], "aorbWei": b["aorbWei"],
         "blockNumber": b["blockNumber"], "logIndex": b["logIndex"],
         "txHash": b["txHash"], "blockTime": None} for b in new_buys]
    merged.sort(key=lambda j: (j["blockNumber"], j.get("logIndex", 0)))
    merged = enrich_joins_with_blocktime(merged[-RECENT_JOINS_KEEP:])
    agg["recentJoins"] = [public_join(j) for j in merged]
    # Internal shape for the merge above needs bnbWei/aorbWei back when
    # this agg is later stored; public_join output already carries the
    # public fields, and build_aggregates' incremental branch re-derives
    # the wei fields from them on the next load. Keep both here so the
    # state writer below has one shape to serialise.
    agg["recentJoins"] = [
        {**j, "bnbWei": int(round(j["bnbAmount"] * TOKEN_DECIMALS)),
         "aorbWei": j["aorbAmount"] * TOKEN_DECIMALS}
        for j in agg["recentJoins"]]
    return agg, new_token_ids, new_buys

def agg_to_state(agg, to_block):
    return {
        "version": STATE_VERSION,
        "lastBlock": to_block,
        "updatedAt": None,  # filled by save_state()
        "claimedWei": agg["claimedWei"],
        "claimedEventCount": agg["claimedEventCount"],
        "presaleRaisedWei": agg["presaleRaisedWei"],
        "presaleBuyers": sorted(agg["presaleBuyers"]),
        "presaleBoughtCount": agg["presaleBoughtCount"],
        "mintCount": agg["mintCount"],
        "tokenOwner": {str(k): v for k, v in agg["tokenOwner"].items()},
        "tokenWindow": {str(k): v for k, v in agg["tokenWindow"].items()},
        "recentJoins": [public_join(j) for j in agg["recentJoins"]],
    }

def check_aggregates(agg, total_fresh, raised_fresh_wei):
    """Incremental consistency checks. Returns a list of failure strings
    (empty = pass). The claimed-vs-pool check is warn-only and lives in
    main(), because a burnExcess() can legitimately break it."""
    fails = []
    if agg["mintCount"] != total_fresh:
        fails.append(f"mint logs={agg['mintCount']} != totalMinted={total_fresh}")
    try:
        ids = {int(k) for k in agg["tokenOwner"]}
    except Exception:
        ids = set()
    if ids != set(range(1, total_fresh + 1)):
        fails.append(f"tokenOwner ids cover {len(ids)} tokens, expected 1..{total_fresh}")
    if agg["presaleRaisedWei"] != raised_fresh_wei:
        fails.append(f"Bought-event raised={agg['presaleRaisedWei']} wei != "
                     f"totalRaised()={raised_fresh_wei} wei")
    return fails

def build_ledger(nft, prev, cur, first_window):
    """Window ledger: reuse sealed entries from the previous orbs.json,
    re-read fills (in parallel) only for windows that can still change
    (unsealed + the last two). Returns (windows, fill_sum)."""
    prev_list = prev.get("windows", []) if isinstance(prev, dict) else []
    prev_map = {w["window"]: w for w in prev_list
                if isinstance(w, dict) and "window" in w}
    start = first_window if first_window is not None else (
        min(prev_map) if prev_map else max(0, cur - 1))
    to_read = set()
    for w in range(start, cur + 1):
        old = prev_map.get(w)
        if old is not None and old.get("sealed") and w < cur:
            continue
        to_read.add(w)
    def read_one(w):
        fill = rpc_call(nft, SEL["windowMinted"] + format(w, "064x"))
        sealed = rpc_call(nft, SEL["windowSealed"] + format(w, "064x")) == 1
        return w, {
            "window": w,
            "startUtc": iso(w * 3600),
            "closeUtc": iso((w + 1) * 3600),
            "fill": fill,
            "sealed": sealed,
            "claimValueAorbPerOrb": tier_value(fill) if sealed else None,
            "claimOpensUtc": iso((w + 1) * 3600 + 1800) if sealed else None,
        }
    fresh = {}
    if to_read:
        with ThreadPoolExecutor(max_workers=CALL_WORKERS) as ex:
            futs = {ex.submit(read_one, w): w for w in sorted(to_read)}
            for fut in as_completed(futs):
                w, entry = fut.result()
                fresh[w] = entry
    windows = []
    for w in range(start, cur + 1):
        if w in fresh:
            windows.append(fresh[w])
        elif w in prev_map:
            windows.append(prev_map[w])
        else:
            windows.append(read_one(w)[1])
    return windows

def main():
    t_start = time.time()
    mint = json.load(open(MINT_JSON))
    contracts = mint.get("contracts") or {}
    nft = contracts.get("nft", "")
    if not nft:
        print("no NFT address in mint.json — orbs.json left as stub")
        return 0
    claim_addr = contracts.get("claim", "")
    presale_addr = contracts.get("presale", "")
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
    # cross-check: claimed_events must equal 12B - claim-pool balance
    # while burnExcess() has never run.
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
    # --- Event scans (incremental when state exists, full otherwise). ---
    # One toBlock for all three filters so they describe the same chain
    # state. On a scan failure the run does NOT silently continue with
    # stale aggregates: the claimed/presale fields fall back exactly as
    # the old script did (balance-derived claimed, omitted presaleBuyers)
    # and owners fall back to ownerOf enumeration — all printed loudly.
    try:
        to_block = latest_block()
    except Exception as e:
        print(f"latest block read failed, event scans skipped: {e}")
        to_block = None
    state = load_state() if to_block is not None else None
    if to_block is not None and state is not None and state["lastBlock"] > to_block:
        print(f"state lastBlock {state['lastBlock']} is ahead of chain head "
              f"{to_block} — full scan fallback")
        state = None
    agg = None
    new_token_ids = []
    scan_failed = False
    if to_block is not None and claim_addr and presale_addr:
        try:
            agg, new_token_ids, _new_buys = build_aggregates(
                nft, claim_addr, presale_addr, to_block, state)
        except Exception as e:
            print(f"event scan failed ({e}); aggregates unavailable")
            scan_failed = True
    # Fresh total/raised for the consistency checks. These MUST be the
    # values AT toBlock (see rpc_call_block): the aggregates describe the
    # chain exactly at toBlock, and a "latest" read taken after a ~30 min
    # full scan already includes newer mints/buys. total_fresh/cur_fresh
    # (latest) are still used for the live window ledger below.
    try:
        total_fresh = rpc_call(nft, SEL["totalMinted"])
        cur_fresh = rpc_call(nft, SEL["currentWindow"])
        raised_fresh = rpc_call(presale_addr, SEL["totalRaised"]) if presale_addr else None
    except Exception as e:
        print(f"fresh total/currentWindow re-read failed, keeping scan-time values: {e}")
        total_fresh, cur_fresh = total, cur
        raised_fresh = snapshot.get("raised_wei")
    total_at_block = None
    raised_at_block = None
    if agg is not None:
        try:
            total_at_block = rpc_call_block(nft, SEL["totalMinted"], to_block)
            raised_at_block = rpc_call_block(presale_addr, SEL["totalRaised"], to_block) if presale_addr else None
        except Exception as e:
            print(f"pinned @toBlock reads failed ({e}) — consistency check skipped, "
                  f"proceeding with the scan figures")
    if agg is not None and total_at_block is not None and raised_at_block is not None:
        fails = check_aggregates(agg, total_at_block, raised_at_block)
        if fails and state is not None:
            print("INCREMENTAL consistency check FAILED: " + "; ".join(fails))
            print("redoing a full-chain scan once")
            try:
                agg, new_token_ids, _new_buys = build_aggregates(
                    nft, claim_addr, presale_addr, to_block, None)
                state = None  # the full scan rebuilt everything; save it as the new state
                fails = check_aggregates(agg, total_at_block, raised_at_block)
                if fails:
                    print("WARNING: full-scan consistency check STILL failing: "
                          + "; ".join(fails) + " — proceeding with fresh full-scan figures")
                else:
                    print("full-scan consistency check OK")
            except Exception as e:
                print(f"full-scan redo failed ({e}); proceeding without aggregates")
                agg = None
                scan_failed = True
        elif fails:
            print("WARNING: full-scan consistency check failing: "
                  + "; ".join(fails) + " — proceeding with fresh full-scan figures")
        else:
            print(f"consistency check OK: mint logs={agg['mintCount']} == "
                  f"totalMinted@{to_block}={total_at_block}; Bought raised == totalRaised()@{to_block}")
    elif agg is not None:
        print("consistency check skipped (no pinned reads); proceeding with scan figures")
    # Claimed cross-check (warn-only): events vs 12B - pool balance.
    claimed_ev = None
    if agg is not None:
        claimed_ev = agg["claimedWei"] // TOKEN_DECIMALS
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
                      f"== 12B - pool balance ({agg['claimedEventCount']} Claimed events)")
    # tokenWindow for newly minted tokens only (incremental) or all tokens
    # (full scan) — parallel. Cached per token forever: a token's mint
    # window never changes.
    if agg is not None and new_token_ids:
        missing = [t for t in new_token_ids if t not in agg["tokenWindow"]]
        if missing:
            print(f"reading tokenWindow for {len(missing)} new token(s) (parallel)")
            agg["tokenWindow"].update(read_token_windows_parallel(nft, missing))
    # --- Previous orbs.json: window ledger base + referral baseline. ---
    prev = {}
    if os.path.exists(ORBS_JSON):
        try:
            prev = json.load(open(ORBS_JSON))
        except Exception:
            prev = {}
    prev_windows = prev.get("windows", []) if isinstance(prev, dict) else []
    first_window = None
    if total_fresh >= 1:
        try:
            first_window = rpc_call(nft, SEL["tokenWindow"] + format(1, "064x"))
        except Exception as e:
            print(f"tokenWindow(1) read failed, backfill start unknown: {e}")
    # NOTE (2026-11-29 fix, kept): `total` / `cur` above were read BEFORE
    # the event scans, so the fills read here already described a LATER
    # chain state than they did. The ledger below reads fills against the
    # scan-time `cur_fresh`; afterwards total/cur are RE-READ and the
    # ledger is repaired (rollover extension + sealing of ended windows),
    # so orbs.json and status.json share ONE consistent read.
    windows = build_ledger(nft, prev, cur_fresh, first_window)
    # --- Consistency repair: one fresh read AFTER the fills. ---
    try:
        total_final = rpc_call(nft, SEL["totalMinted"])
        cur_final = rpc_call(nft, SEL["currentWindow"])
    except Exception as e:
        print(f"final total/currentWindow re-read failed, keeping scan-time values: {e}")
        total_final, cur_final = total_fresh, cur_fresh
    if cur_final > cur_fresh:
        print(f"window rolled over during run: {cur_fresh} -> {cur_final}; repairing ledger")
        by_id = {w["window"]: w for w in windows}
        for w in range(cur_fresh + 1, cur_final + 1):
            if w not in by_id:
                windows.append(build_ledger(nft, {"windows": windows}, w, w)[-1])
        windows.sort(key=lambda e: e["window"])
    elif cur_final < cur_fresh:
        print(f"WARNING: currentWindow moved backwards {cur_fresh} -> {cur_final}; keeping scan-time ledger")
        cur_final = cur_fresh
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
    # A failure here writes null for that field only (never 0, never stale).
    try:
        snapshot["cur_fill"] = rpc_call(nft, SEL["windowMinted"] + format(cur_final, "064x"))
        snapshot["cur_paid"] = rpc_call(nft, SEL["windowPaid"] + format(cur_final, "064x"))
    except Exception as e:
        print(f"final current-window fill read failed, writing null: {e}")
        snapshot["cur_fill"] = None
        snapshot["cur_paid"] = None
    fill_sum = sum(e["fill"] for e in windows)
    if fill_sum != total_final:
        print(f"WARNING: sum of listed window fills ({fill_sum}) != totalMinted ({total_final})")
    else:
        print(f"fill check OK: sum of window fills ({fill_sum}) == totalMinted ({total_final})")
    total, cur = total_final, cur_final

    # --- Owner enumeration (shared by referral standings + agents board) ---
    # Event-based: the merged tokenOwner map from the incremental state
    # (or the full replay). No token cap, and secondary transfers move
    # the token to its new owner. Fallback on scan failure:
    # ownerOf(1..total).
    owners = {}
    owner_tokens = {}
    if agg is not None:
        token_owner = {int(k): v for k, v in agg["tokenOwner"].items()}
        for tid, wallet in token_owner.items():
            owner_tokens.setdefault(wallet, []).append(tid)
        for tids in owner_tokens.values():
            tids.sort()
        owners = {w: len(t) for w, t in owner_tokens.items()}
        print(f"owners from Transfer logs: {len(owners)} wallets, "
              f"{agg['mintCount']} mints")
    else:
        owner_tokens, owners = enumerate_owners_ownerof(nft, total)

    # --- Referral standings (contest + leaderboard data) ---
    # Read referralCount(owner) per unique owner, in parallel. Weekly
    # delta uses a baseline persisted in orbs.json itself, reset each
    # ISO week. A failed per-owner read keeps the previous run's value
    # when known, never 0 on a transient error.
    referrals = {"week": None, "standings": []}
    try:
        prev_ref = prev.get("referrals") or {}
        prev_counts = {s["wallet"]: s["invitees"]
                       for s in prev_ref.get("standings", [])
                       if isinstance(s, dict) and "wallet" in s}
        counts = read_referral_counts_parallel(nft, list(owners), prev_counts)
        now = datetime.now(timezone.utc)
        week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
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
    # windowsPlayed is derived from the cached tokenWindow map (per token,
    # immutable) joined to current owners — no per-token RPC except for
    # tokens minted since the last run (read above).
    agents = {"standings": []}
    try:
        played = {}
        if agg is not None:
            for wallet, tids in owner_tokens.items():
                played[wallet] = {agg["tokenWindow"].get(tid) for tid in tids
                                  if agg["tokenWindow"].get(tid) is not None}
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
    # Persist the incremental state now that the aggregates are durable
    # in orbs.json (lastBlock = the toBlock all three scans share).
    if agg is not None and to_block is not None:
        try:
            save_state(agg_to_state(agg, to_block))
            print(f"refresh_state.json saved: lastBlock={to_block}")
        except Exception as e:
            print(f"WARNING: refresh_state.json save failed ({e}) — next run falls back to a full scan")

    # --- status.json: compact machine-readable snapshot, all live reads ---
    try:
        token = contracts.get("token", "")
        claim = contracts.get("claim", "")
        presale = contracts.get("presale", "")
        if not (token and claim and presale):
            raise RuntimeError("token/claim/presale missing from mint.json contracts")
        if not snapshot:
            raise RuntimeError("status snapshot reads failed earlier in this run")
        claim_bal = snapshot.get("claim_bal")
        nft_bal = snapshot.get("nft_bal")
        liability = snapshot.get("liability")
        cur_fill = snapshot.get("cur_fill")
        if cur_fill is None:
            try:
                cur_fill = rpc_call(nft, SEL["windowMinted"] + format(cur, "064x"))
            except Exception as e:
                print(f"current-window fill re-read failed, writing null: {e}")
                cur_fill = None
        cur_paid = snapshot.get("cur_paid")
        raised_wei = snapshot.get("raised_wei")
        raised_bnb = (raised_wei / TOKEN_DECIMALS) if raised_wei is not None else None
        presale_buyers = None
        if agg is not None:
            presale_buyers = len(agg["presaleBuyers"])
        # $AORB sold = raised BNB x the fixed presale rate (200M per BNB).
        # Exact integer math: raised_wei * 200,000,000 // 1e18.
        presale_sold = (raised_wei * PRESALE_TOKENS_PER_BNB // TOKEN_DECIMALS
                        if raised_wei is not None else None)
        # "claimed" is the sum of Claimed-event payouts (see the event scan
        # above). It is burnExcess-proof: burnExcess() moves pool $AORB to
        # DEAD without emitting Claimed. Only if the event scan failed do
        # we fall back to the balance-derived figure, which then carries
        # that miscount risk (already warned about above). If neither is
        # available, the field is null.
        claimed = claimed_ev
        if claimed is None and claim_bal is not None:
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
        # recentJoins: last 5 real presale buys, newest first. Only
        # written from the event scan — never fabricated. If the scan
        # failed, the previous status.json value is NOT reused (stale);
        # the field is an empty list.
        recent_joins = []
        if agg is not None:
            recent_joins = sorted(
                (public_join(j) for j in agg["recentJoins"]),
                key=lambda j: (j["blockNumber"],), reverse=True)
        status = {
            "updatedAt": iso(int(time.time())),
            "minted": total,
            "claimed": claimed,
            "referralPaid": (REFERRAL_STOCK_AORB - nft_bal) if nft_bal is not None else None,
            "unclaimedLiability": liability,
            "currentWindow": cur,
            "currentWindowMinted": cur_fill,
            "currentWindowPaid": cur_paid,
            "presaleRaisedBNB": (int(raised_bnb) if raised_bnb == int(raised_bnb) else raised_bnb)
                if raised_bnb is not None else None,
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
            "recentJoins": recent_joins,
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
              f"orbsInClosedWindows={status['orbsInClosedWindows']} "
              f"recentJoins={len(status['recentJoins'])}")
    except Exception as e:
        print(f"status.json skipped: {e}")
    print(f"run finished in {time.time() - t_start:.1f}s")
    return 0

if __name__ == "__main__":
    sys.exit(main())
