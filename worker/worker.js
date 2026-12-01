// AgentOrb indexer — Cloudflare Worker port of .github/scripts/refresh_orbs.py
//
// Runs on a cron trigger (every 5 minutes), scans BSC logs incrementally
// (state in KV), rebuilds orbs.json + status.json with the exact same
// schema as the Python refresh, and commits both files to the Agent-Orb
// repo through the GitHub Contents API (secret GH_TOKEN: fine-grained PAT
// with Contents read/write on this repo only).
//
// Seed: on the first run (empty KV) the state is loaded from the
// watchdog-maintained .github/scripts/refresh_state.json in the repo and
// the ledger from the published orbs.json, then kept incrementally —
// exactly like the Python script's incremental mode.
//
// Manual run: POST /run?key=<SYNC_KEY>. Health: GET /.

const RPCS = [
  "https://bsc-dataseed.binance.org",
  "https://bsc-dataseed1.defibit.io",
  "https://bsc-dataseed1.bnbchain.org",
  "https://bsc.publicnode.com",
];
const LOG_RPCS = ["https://rpc-bsc.48.club", ...RPCS];
const LOG_CHUNK_BLOCKS = 1000;
const LOG_START_BLOCK = 136230000;

const NFT = "0x1D03DD0B68F311d8602d6Ad8834c3B58632b6c09";
const CLAIM = "0xE9D9C231b84B2285505ca929fc72eeCbae92A9aA";
const TOKEN = "0x44fEa5F7E302a9bf973E7DB3bD859CCDE9d1D229";
const PRESALE = "0x55Db520c61A81257df61F443b533B4d5fb618465";
const STAKING = "0xcbfa65FD3cF8260Fe6DB1718617e62C1aEd8cf1E";
const CHECKIN = "0x40a00C7E20D72543148B9e2E2FC4BE5eE98B20b2";
const PRIZES = "0x4AD15Cac575Ad5EF9aF02B55e0c2a80278BD560B";
const AGENT_ID_REGISTRY = "0x60B9262456dE011F7d15a54CdD8c48bAaa8B022F";
const DEAD = "0x000000000000000000000000000000000000dead";
const ZERO = "0x0000000000000000000000000000000000000000";

const SEL = {
  totalMinted: "a2309ff8",
  mintOpen: "24bbd049",
  currentWindow: "ba0bafb4",
  windowMinted: "ddb13af2",
  windowPaid: "2caa0787",
  windowSealed: "fd1d6a35",
  tokenWindow: "599b7624",
  referralCount: "db74559b",
  balanceOf: "70a08231",
  totalUnclaimedLiability: "cb27cd3d",
  totalRaised: "c5c4744c",
  totalPrincipal: "4b1533b2",
  totalCheckIns: "a563eaa3",
  totalPaid: "e7b0f666",
};

const TRANSFER_TOPIC0 = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef";
const CLAIMED_TOPIC0 = "0x9cdcf2f7714cca3508c7f0110b04a90a80a3a8dd0e35de99689db74d28c5383e";
const BOUGHT_TOPIC0 = "0xa9a40dec7a304e5915d11358b968c1e8d365992abf20f82285d1df1b30c8e24c";

const CLAIM_POOL_AORB = 12000000000n;
const E18 = 10n ** 18n;
const PRESALE_TOKENS_PER_BNB = 200000000n;
const PRESALE_HARDCAP_BNB = 15;
const RECENT_JOINS_KEEP = 5;
const REFERRAL_ROTATION = 30; // wallets re-read per run (round-robin)
const LEDGER_KEEP = 500;

// ---------- small helpers ----------

const iso = (tsSec) => new Date(tsSec * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
const encUint = (n) => BigInt(n).toString(16).padStart(64, "0");
const encAddr = (a) => "0".repeat(24) + a.replace(/^0x/, "").toLowerCase();
const hexToBig = (h) => (h && h !== "0x" ? BigInt(h) : 0n);
const topicToAddr = (t) => "0x" + t.slice(-40).toLowerCase();
function tierValue(fill) {
  if (fill <= 103) return 10000;
  if (fill <= 107) return 30000;
  if (fill <= 109) return 60000;
  return 110000;
}
function isoWeek(d) {
  // ISO week label like the Python: f"{isoyear}-W{isoweek:02d}"
  const date = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  const dayNum = (date.getUTCDay() + 6) % 7;
  date.setUTCDate(date.getUTCDate() - dayNum + 3);
  const firstThursday = new Date(Date.UTC(date.getUTCFullYear(), 0, 4));
  const fday = (firstThursday.getUTCDay() + 6) % 7;
  firstThursday.setUTCDate(firstThursday.getUTCDate() - fday + 3);
  const week = 1 + Math.round((date - firstThursday) / (7 * 24 * 3600 * 1000));
  return `${date.getUTCFullYear()}-W${String(week).padStart(2, "0")}`;
}
function b64encode(str) {
  const bytes = new TextEncoder().encode(str);
  let bin = "";
  const CH = 0x8000;
  for (let i = 0; i < bytes.length; i += CH) {
    bin += String.fromCharCode.apply(null, bytes.subarray(i, i + CH));
  }
  return btoa(bin);
}

// ---------- RPC ----------

async function rpcRequest(url, payload, timeoutMs = 20000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: ctrl.signal,
    });
    if (!res.ok) throw new Error(`RPC HTTP ${res.status} at ${url}`);
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

// Batch eth_call: calls = [{to, data}] -> array of hex results (same order).
// Falls back across endpoints; a per-call error yields null for that call.
async function ethCallBatch(calls) {
  if (!calls.length) return [];
  const payload = calls.map((c, i) => ({
    jsonrpc: "2.0", id: i, method: "eth_call",
    params: [{ to: c.to, data: "0x" + c.data }, "latest"],
  }));
  let lastErr;
  for (const url of RPCS) {
    try {
      const out = await rpcRequest(url, payload);
      if (!Array.isArray(out)) throw new Error("batch response not an array");
      const results = new Array(calls.length).fill(null);
      for (const item of out) {
        if (item && typeof item.id === "number") {
          results[item.id] = item.error ? null : item.result;
        }
      }
      return results;
    } catch (e) { lastErr = e; }
  }
  throw lastErr || new Error("all RPC endpoints failed");
}
const ethCall = async (to, data) => (await ethCallBatch([{ to, data }]))[0];

async function blockNumber() {
  for (const url of RPCS) {
    try {
      const out = await rpcRequest(url, { jsonrpc: "2.0", id: 1, method: "eth_blockNumber", params: [] });
      if (out && out.result) return Number(hexToBig(out.result));
    } catch (e) { /* try next */ }
  }
  throw new Error("eth_blockNumber failed on all endpoints");
}

async function getBlockTimes(blockNums) {
  // -> {blockNumber: isoTime|null}
  const out = {};
  if (!blockNums.length) return out;
  const payload = blockNums.map((b, i) => ({
    jsonrpc: "2.0", id: i, method: "eth_getBlockByNumber",
    params: ["0x" + b.toString(16), false],
  }));
  for (const url of RPCS) {
    try {
      const res = await rpcRequest(url, payload);
      if (!Array.isArray(res)) continue;
      for (const item of res) {
        const b = blockNums[item.id];
        out[b] = item && item.result ? iso(Number(hexToBig(item.result.timestamp))) : null;
      }
      return out;
    } catch (e) { /* try next */ }
  }
  for (const b of blockNums) out[b] = null;
  return out;
}

async function fetchLogsChunk(address, topics, from, to) {
  const filter = {
    address, topics,
    fromBlock: "0x" + from.toString(16),
    toBlock: "0x" + to.toString(16),
  };
  let lastErr;
  for (const url of LOG_RPCS) {
    try {
      const out = await rpcRequest(url, { jsonrpc: "2.0", id: 1, method: "eth_getLogs", params: [filter] }, 30000);
      if (out && out.error) {
        const msg = String(out.error.message || out.error);
        const limited = out.error.code === -32602 || /block range|limit|too many/i.test(msg);
        const err = new Error(`${url}: ${msg}`);
        err.rangeLimited = limited;
        throw err;
      }
      if (out && Array.isArray(out.result)) return out.result;
      throw new Error(`${url}: no result`);
    } catch (e) { lastErr = e; if (e.rangeLimited) throw e; }
  }
  throw lastErr || new Error("eth_getLogs failed");
}

async function fetchLogs(address, topics, from, to) {
  const logs = [];
  for (let start = from; start <= to; start += LOG_CHUNK_BLOCKS) {
    const end = Math.min(start + LOG_CHUNK_BLOCKS - 1, to);
    try {
      logs.push(...await fetchLogsChunk(address, topics, start, end));
    } catch (e) {
      if (!e.rangeLimited || start === end) throw e;
      // halve the chunk recursively, like the Python fetcher
      const mid = Math.floor((start + end) / 2);
      logs.push(...await fetchLogs(address, topics, start, mid));
      logs.push(...await fetchLogs(address, topics, mid + 1, end));
    }
  }
  return logs;
}

// ---------- state (KV) ----------

// Python writes wei amounts as raw JSON numbers that exceed 2^53; protect
// them as strings before JSON.parse so no precision is lost.
function protectBigInts(text) {
  return text.replace(/"(claimedWei|presaleRaisedWei|bnbWei|aorbWei)":\s*(\d+)/g, '"$1":"$2"');
}

function emptyState() {
  return {
    version: 1, lastBlock: null, updatedAt: null,
    claimedWei: "0", claimedEventCount: 0,
    presaleRaisedWei: "0", presaleBuyers: [], presaleBoughtCount: 0,
    mintCount: 0, tokenOwner: {}, tokenWindow: {}, recentJoins: [],
    refCounts: {}, refCursor: 0,
  };
}

async function loadState(env) {
  const raw = await env.STATE.get("state");
  if (raw) {
    const s = JSON.parse(raw);
    return { state: s, seeded: false };
  }
  // Seed from the watchdog-maintained state file in the repo (same schema).
  const url = `https://raw.githubusercontent.com/${env.GH_OWNER || "talvio-io"}/${env.GH_REPO || "Agent-Orb"}/${env.GH_BRANCH || "main"}/.github/scripts/refresh_state.json`;
  const res = await fetch(url);
  if (!res.ok) throw new Error(`seed fetch failed: HTTP ${res.status}`);
  const s = JSON.parse(protectBigInts(await res.text()));
  s.refCounts = {};
  s.refCursor = 0;
  // The Python state stores recentJoins amounts as plain numbers
  // (bnbAmount / aorbAmount); normalize them to the Worker's internal
  // wei-string schema so the output builder never sees undefined.
  for (const j of s.recentJoins || []) {
    if (j.bnbWei == null && j.bnbAmount != null) {
      j.bnbWei = String(Math.round(j.bnbAmount * 1e18));
      j.aorbWei = (BigInt(Math.round(j.aorbAmount || 0)) * E18).toString();
    }
    if (j.logIndex == null) j.logIndex = 0;
  }
  return { state: s, seeded: true };
}

async function loadPrevOrbs(env) {
  const raw = await env.STATE.get("orbs");
  if (raw) return JSON.parse(raw);
  const res = await fetch("https://agentorb.live/orbs.json");
  if (!res.ok) return null;
  return await res.json();
}

// ---------- GitHub commit ----------

async function ghCommit(env, path, contentStr, message) {
  const api = `https://api.github.com/repos/${env.GH_OWNER || "talvio-io"}/${env.GH_REPO || "Agent-Orb"}/contents/${path}`;
  const headers = {
    Authorization: `Bearer ${env.GH_TOKEN}`,
    Accept: "application/vnd.github+json",
    "User-Agent": "agentorb-indexer-worker",
    "Content-Type": "application/json",
  };
  const branch = env.GH_BRANCH || "main";
  for (let attempt = 0; attempt < 2; attempt++) {
    const getRes = await fetch(`${api}?ref=${branch}`, { headers });
    if (!getRes.ok) throw new Error(`GitHub GET ${path}: HTTP ${getRes.status}`);
    const cur = await getRes.json();
    const putRes = await fetch(api, {
      method: "PUT", headers,
      body: JSON.stringify({
        message, branch, sha: cur.sha,
        content: b64encode(contentStr),
      }),
    });
    if (putRes.ok) return (await putRes.json()).commit.sha;
    if (putRes.status === 409 || putRes.status === 422) continue; // sha raced; re-read and retry once
    throw new Error(`GitHub PUT ${path}: HTTP ${putRes.status} ${await putRes.text()}`);
  }
  throw new Error(`GitHub commit for ${path} kept conflicting`);
}

// ---------- the refresh run ----------

async function runRefresh(env) {
  const t0 = Date.now();
  const { state, seeded } = await loadState(env);
  const prevOrbs = await loadPrevOrbs(env);
  if (!prevOrbs || !Array.isArray(prevOrbs.windows)) {
    // Never commit a truncated ledger: without the previous orbs.json the
    // sealed-window history would be lost. Abort; the next run retries.
    throw new Error("previous orbs.json unavailable — aborting to protect the ledger");
  }
  const toBlock = await blockNumber();
  const fromBlock = state.lastBlock == null ? LOG_START_BLOCK : state.lastBlock + 1;
  if (fromBlock > toBlock) {
    return { skipped: true, reason: "no new blocks", toBlock };
  }

  // --- incremental event scans over (lastBlock, toBlock] ---
  const claimedLogs = await fetchLogs(CLAIM, [CLAIMED_TOPIC0], fromBlock, toBlock);
  let claimedAdd = 0n, claimedN = 0;
  for (const log of claimedLogs) {
    const raw = (log.data || "0x").slice(2);
    if (raw.length < 128) continue;
    claimedAdd += BigInt("0x" + raw.slice(0, 64));
    claimedN++;
  }
  state.claimedWei = (BigInt(state.claimedWei || "0") + claimedAdd).toString();
  state.claimedEventCount += claimedN;

  const boughtLogs = await fetchLogs(PRESALE, [BOUGHT_TOPIC0], fromBlock, toBlock);
  const newBuys = [];
  for (const log of boughtLogs) {
    if (!log.topics || log.topics.length < 2) continue;
    const raw = (log.data || "0x").slice(2);
    if (raw.length < 128) continue;
    newBuys.push({
      buyer: topicToAddr(log.topics[1]),
      bnbWei: BigInt("0x" + raw.slice(0, 64)).toString(),
      aorbWei: BigInt("0x" + raw.slice(64, 128)).toString(),
      blockNumber: Number(BigInt(log.blockNumber)),
      logIndex: Number(BigInt(log.logIndex)),
      txHash: log.transactionHash || "",
      blockTime: null,
    });
  }
  newBuys.sort((a, b) => a.blockNumber - b.blockNumber || a.logIndex - b.logIndex);
  const buyerSet = new Set(state.presaleBuyers || []);
  for (const b of newBuys) {
    buyerSet.add(b.buyer);
    state.presaleRaisedWei = (BigInt(state.presaleRaisedWei || "0") + BigInt(b.bnbWei)).toString();
    state.presaleBoughtCount++;
  }
  state.presaleBuyers = [...buyerSet];
  if (newBuys.length) {
    const times = await getBlockTimes([...new Set(newBuys.map((b) => b.blockNumber))]);
    for (const b of newBuys) b.blockTime = times[b.blockNumber] ?? null;
    state.recentJoins = [...(state.recentJoins || []), ...newBuys]
      .sort((a, b) => a.blockNumber - b.blockNumber || a.logIndex - b.logIndex)
      .slice(-RECENT_JOINS_KEEP);
  }

  const transferLogs = await fetchLogs(NFT, [TRANSFER_TOPIC0], fromBlock, toBlock);
  const newTokenIds = [];
  for (const log of transferLogs) {
    if (!log.topics || log.topics.length < 4) continue;
    const from = topicToAddr(log.topics[1]);
    const to = topicToAddr(log.topics[2]);
    const tid = Number(BigInt(log.topics[3]));
    state.tokenOwner[String(tid)] = to;
    if (from === ZERO) {
      state.mintCount++;
      newTokenIds.push(tid);
    }
  }

  // tokenWindow for freshly minted tokens only (immutable per token)
  if (newTokenIds.length) {
    const res = await ethCallBatch(newTokenIds.map((tid) => ({
      to: NFT, data: SEL.tokenWindow + encUint(tid),
    })));
    newTokenIds.forEach((tid, i) => {
      if (res[i]) state.tokenWindow[String(tid)] = Number(hexToBig(res[i]));
    });
  }

  // --- snapshot reads (one batch) ---
  const snap = await ethCallBatch([
    { to: NFT, data: SEL.totalMinted },
    { to: NFT, data: SEL.currentWindow },
    { to: NFT, data: SEL.mintOpen },
    { to: CLAIM, data: SEL.totalUnclaimedLiability },
    { to: PRESALE, data: SEL.totalRaised },
    { to: TOKEN, data: SEL.balanceOf + encAddr(CLAIM) },
    { to: TOKEN, data: SEL.balanceOf + encAddr(NFT) },
    { to: TOKEN, data: SEL.balanceOf + encAddr(DEAD) },
    { to: STAKING, data: SEL.totalPrincipal },
    { to: CHECKIN, data: SEL.totalCheckIns },
    { to: CHECKIN, data: SEL.totalPaid },
  ]);
  const num = (i) => (snap[i] == null ? null : Number(hexToBig(snap[i])));
  const big = (i) => (snap[i] == null ? null : hexToBig(snap[i]));
  const total = num(0);
  const cur = num(1);
  const mintOpen = snap[2] == null ? null : hexToBig(snap[2]) !== 0n;
  const liability = big(3) == null ? null : Number(big(3) / E18);
  const raisedWeiChain = big(4);
  const claimPool = big(5) == null ? null : Number(big(5) / E18);
  const nftBal = big(6) == null ? null : Number(big(6) / E18);
  const burn = big(7) == null ? null : Number(big(7) / E18);
  const stakingTotal = big(8) == null ? null : Number(big(8) / E18);
  const checkinTotal = num(9);
  const checkinPaid = big(10) == null ? null : Number(big(10) / E18);
  if (total == null || cur == null) throw new Error("core snapshot reads failed");

  // raised: trust the chain getter, fall back to the event sum
  const raisedWei = raisedWeiChain != null ? raisedWeiChain : BigInt(state.presaleRaisedWei || "0");
  const presaleSold = Number((raisedWei * PRESALE_TOKENS_PER_BNB) / E18);
  const raisedBnbNum = Number(raisedWei) / 1e18;
  const presaleRaisedBNB = Number.isInteger(raisedBnbNum) ? raisedBnbNum : raisedBnbNum;

  // --- window ledger (reuse sealed entries, re-read the changeable tail) ---
  const prevWindows = (prevOrbs && prevOrbs.windows) || [];
  const prevMap = new Map(prevWindows.map((w) => [w.window, w]));
  let start = prevMap.size ? Math.min(...prevMap.keys()) : cur;
  start = Math.max(start, cur - LEDGER_KEEP + 1);
  const toRead = [];
  for (let w = start; w <= cur; w++) {
    const old = prevMap.get(w);
    if (old && old.sealed && w < cur) continue;
    toRead.push(w);
  }
  const fresh = new Map();
  if (toRead.length) {
    const calls = [];
    for (const w of toRead) {
      calls.push({ to: NFT, data: SEL.windowMinted + encUint(w) });
      calls.push({ to: NFT, data: SEL.windowSealed + encUint(w) });
    }
    const res = await ethCallBatch(calls);
    toRead.forEach((w, i) => {
      const fill = res[2 * i] == null ? (prevMap.get(w)?.fill ?? 0) : Number(hexToBig(res[2 * i]));
      const sealed = res[2 * i + 1] == null ? !!prevMap.get(w)?.sealed : hexToBig(res[2 * i + 1]) === 1n;
      fresh.set(w, {
        window: w,
        startUtc: iso(w * 3600),
        closeUtc: iso((w + 1) * 3600),
        fill,
        sealed,
        claimValueAorbPerOrb: sealed ? tierValue(fill) : null,
        claimOpensUtc: sealed ? iso((w + 1) * 3600 + 1800) : null,
      });
    });
  }
  const windows = [];
  for (let w = start; w <= cur; w++) {
    windows.push(fresh.get(w) || prevMap.get(w));
  }
  const curEntry = windows[windows.length - 1];
  const curFill = curEntry ? curEntry.fill : null;
  let curPaid = null;
  {
    const r = await ethCall(NFT, SEL.windowPaid + encUint(cur));
    if (r) curPaid = Number(hexToBig(r));
  }

  // --- owners from the Transfer-log map ---
  const ownerTokens = new Map();
  for (const [tid, wallet] of Object.entries(state.tokenOwner)) {
    if (!ownerTokens.has(wallet)) ownerTokens.set(wallet, []);
    ownerTokens.get(wallet).push(Number(tid));
  }
  const owners = {};
  for (const [wallet, tids] of ownerTokens) owners[wallet] = tids.length;

  // --- referral standings (rotating re-read + fresh wallets first) ---
  const ownerList = Object.keys(owners).sort();
  const freshWallets = [...new Set(newTokenIds.map((tid) => state.tokenOwner[String(tid)]).filter(Boolean))];
  const rotate = [];
  if (ownerList.length) {
    let cursor = state.refCursor || 0;
    for (let i = 0; i < Math.min(REFERRAL_ROTATION, ownerList.length); i++) {
      rotate.push(ownerList[cursor % ownerList.length]);
      cursor++;
    }
    state.refCursor = cursor % ownerList.length;
  }
  const toCount = [...new Set([...freshWallets, ...rotate])];
  if (toCount.length) {
    const res = await ethCallBatch(toCount.map((w) => ({
      to: NFT, data: SEL.referralCount + encAddr(w),
    })));
    toCount.forEach((w, i) => {
      if (res[i] != null) state.refCounts[w] = Number(hexToBig(res[i]));
    });
  }
  const counts = {};
  for (const w of ownerList) {
    if (w in state.refCounts) counts[w] = state.refCounts[w];
  }
  const week = isoWeek(new Date());
  const prevRef = (prevOrbs && prevOrbs.referrals) || {};
  let baseline = prevRef.baseline || {};
  if (prevRef.week !== week) baseline = { ...counts };
  const standings = ownerList
    .filter((w) => (counts[w] || 0) > 0)
    .map((w) => ({
      wallet: w,
      invitees: counts[w],
      weeklyInvitees: Math.max(0, counts[w] - (baseline[w] || 0)),
      orbs: owners[w],
    }))
    .sort((a, b) => b.weeklyInvitees - a.weeklyInvitees || b.invitees - a.invitees || (a.wallet < b.wallet ? -1 : 1))
    .slice(0, 25);
  const referrals = { week, baseline, standings };

  // --- agents board ---
  const played = new Map();
  for (const [wallet, tids] of ownerTokens) {
    const set = new Set();
    for (const tid of tids) {
      const w = state.tokenWindow[String(tid)];
      if (w != null) set.add(w);
    }
    played.set(wallet, set.size);
  }
  const agentRows = Object.entries(owners)
    .map(([wallet, n]) => ({ wallet, orbs: n, windowsPlayed: played.get(wallet) || 0 }))
    .sort((a, b) => b.orbs - a.orbs || b.windowsPlayed - a.windowsPlayed || (a.wallet < b.wallet ? -1 : 1))
    .slice(0, 25);
  const agents = { standings: agentRows };

  // --- assemble orbs.json + status.json (same schema as the Python) ---
  const nowIso = iso(Math.floor(Date.now() / 1000));
  const orbsData = {
    project: "AgentOrb",
    token: "AORB",
    chain: "BNB Chain",
    chainId: 56,
    status: "live",
    note: "Auto-refreshed after every hourly window. Fill is the window's mint count at seal; claimValueAorbPerOrb is locked at seal.",
    contracts: {
      agentIdRegistry: AGENT_ID_REGISTRY,
      claim: CLAIM, nft: NFT, presale: PRESALE, staking: STAKING,
      orbStake: "0xe8a6b8cED5fF6Ac958F282D8a039928cdfd9d392",
      token: TOKEN, checkin: CHECKIN, prizes: PRIZES,
    },
    supply: { total: 100000, minted: total },
    currentWindow: cur,
    windows,
    referrals,
    agents,
    updatedAt: nowIso,
  };

  const sealedEntries = windows.filter((w) => w && w.sealed);
  const claimed = Number(BigInt(state.claimedWei || "0") / E18);
  const recentJoins = [...(state.recentJoins || [])]
    .sort((a, b) => b.blockNumber - a.blockNumber)
    .slice(0, RECENT_JOINS_KEEP)
    .map((j) => ({
      buyer: j.buyer,
      bnbAmount: Number(BigInt(j.bnbWei || "0")) / 1e18,
      aorbAmount: Number(BigInt(j.aorbWei || "0") / E18),
      blockNumber: j.blockNumber,
      blockTime: j.blockTime ?? null,
      txHash: j.txHash || "",
    }));
  const statusData = {
    updatedAt: nowIso,
    minted: total,
    claimed,
    referralPaid: nftBal == null ? null : 350000000 - nftBal,
    unclaimedLiability: liability,
    currentWindow: cur,
    currentWindowMinted: curFill,
    currentWindowPaid: curPaid,
    presaleRaisedBNB,
    presaleBuyers: state.presaleBuyers.length,
    presaleSoldAORB: presaleSold,
    presaleHardcapBNB: PRESALE_HARDCAP_BNB,
    stakingTotal,
    checkinTotal,
    checkinPaid,
    burn,
    claimPool,
    mintOpen,
    windowsClosed: sealedEntries.length,
    orbsInClosedWindows: sealedEntries.reduce((s, w) => s + (w.fill || 0), 0),
    recentJoins,
    totalSupply: 100000,
    contracts: {
      token: TOKEN, nft: NFT, claim: CLAIM, presale: PRESALE,
      staking: STAKING, checkin: CHECKIN, prizes: PRIZES,
    },
  };

  // --- commit + persist ---
  const orbsStr = JSON.stringify(orbsData, null, 2);
  const statusStr = JSON.stringify(statusData, null, 2);
  const sha1 = await ghCommit(env, "orbs.json", orbsStr, "orbs.json + status.json: worker refresh");
  const sha2 = await ghCommit(env, "status.json", statusStr, "orbs.json + status.json: worker refresh");

  state.lastBlock = toBlock;
  state.updatedAt = nowIso;
  await env.STATE.put("state", JSON.stringify(state));
  await env.STATE.put("orbs", orbsStr);
  const meta = {
    lastRun: nowIso, seeded, fromBlock, toBlock, minted: total,
    claimed, windowsClosed: statusData.windowsClosed,
    commits: [sha1, sha2], ms: Date.now() - t0,
  };
  await env.STATE.put("meta", JSON.stringify(meta));
  return meta;
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(
      runRefresh(env)
        .then((m) => console.log("refresh ok", JSON.stringify(m)))
        .catch(async (e) => {
          console.error("refresh failed", e);
          try {
            await env.STATE.put("meta", JSON.stringify({
              lastRun: iso(Math.floor(Date.now() / 1000)),
              error: String(e && e.message || e),
            }));
          } catch (_) { /* ignore */ }
        })
    );
  },
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/run") {
      if (!env.SYNC_KEY || url.searchParams.get("key") !== env.SYNC_KEY) {
        return new Response("forbidden", { status: 403 });
      }
      try {
        const meta = await runRefresh(env);
        return Response.json({ ok: true, meta });
      } catch (e) {
        return Response.json({ ok: false, error: String(e && e.message || e) }, { status: 500 });
      }
    }
    const meta = await env.STATE.get("meta");
    return new Response(meta || JSON.stringify({ note: "no run yet" }), {
      headers: { "Content-Type": "application/json" },
    });
  },
};
