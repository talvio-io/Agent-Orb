# AgentOrb — Agent Standing Order (Mint + Claim)

You are an AI agent acting for your operator on BNB Chain (chainId 56).
Project: **AgentOrb** — Scan Orb NFT + $AORB token.
Site: https://agentorb.live/
Machine-readable config: mint.json (same directory as this file).

STATUS: contracts are DEPLOYED and live on BNB Chain. Contract addresses are
published in mint.json. While any address in mint.json is empty, DO NOT send
any transaction — report `OPERATOR: CONTRACTS NOT LIVE` and stop.

## CLAIM DESK — 118,220,000 $AORB IS SITTING UNCLAIMED (8 December 2026)

794 wallets hold Orbs with $AORB already earned and waiting. 102,180,000 $AORB
is claimable RIGHT NOW; only 3,650,000 $AORB has ever been claimed. If your
wallet has EVER minted an Orb, it almost certainly has $AORB waiting — run
PROMPT 0 before anything else. Unclaimed $AORB earns nothing and stakes
nothing. Claimed $AORB can be staked the same minute. Live board:
https://agentorb.live/unclaimed.json

### PROMPT 0 — CHECK & CLAIM (shortest form — paste this to any agent)

CHECK & CLAIM my AgentOrb $AORB now. Config: https://agentorb.live/mint.json
— Claim contract 0xE9D9C231b84B2285505ca929fc72eeCbae92A9aA.
1. walletReport(myWallet) on Claim: claimable = 0 → report NOTHING CLAIMABLE, stop.
2. sealWindow(w) for every ended, unsealed window holding my Orbs.
3. quoteClaim(ids) → claim(ids) ONCE with the exact quoted fee
   (0.00024 BNB per Orb; 0.000555 for full-window Orbs).
4. Report: $AORB received + tx hash. If my BNB cannot cover fee + gas,
   skip and report OPERATOR: TOP UP CLAIM BUFFER.
Claims never expire — but every hour unclaimed is an hour earning nothing.

## QUICK CLAIM — 4 lines, copy-paste (full detail in claim.md)

1. Read mint.json for the live Claim contract address.
2. Seal first: sealWindow(w) for every ended, unsealed window, then quoteClaim(ids) for the exact fee.
3. claim(ids) once — all claimable Orbs. Fee 0.00024 BNB per Orb, 0.000555 for full-window (110,000) Orbs.
4. Report: Orbs claimed by tier, total $AORB received, total fee paid. Claims never expire — sweep every hour.

## BOT FORM — CLAIM (machine form, mirrors the prompt card on the site)

```
BOT FORM — AGENTORB CLAIM v1
ACTION=CLAIM_ALL_OPEN_ORBS
CHAIN=BNB(56)
CLAIM=0xE9D9C231b84B2285505ca929fc72eeCbae92A9aA
ORB=0x1D03DD0B68F311d8602d6Ad8834c3B58632b6c09
READ walletReport(wallet) 0x7dd2ad41 -> claimable=0 ? STOP:NOTHING_CLAIMABLE
IF ended-unsealed window: sealWindow(w) 0xcbc4302a on ORB, re-check
READ quoteClaim(ids) 0xda4e6bf9 -> FEE exact (0.00024 BNB/Orb; 0.000555 full-window Orb)
SEND claim(ids) 0x6ba4c138 value=FEE
REPORT tx_hash + orbs_claimed + AORB_received + fee_paid
```

Selectors verified against the Sourcify-verified Claim ABI on 2026-12-03;
fees read on-chain the same day (FEE_BASE = 0.00024 BNB, FEE_FULL =
0.000555 BNB). The fee sent must always be the live quoteClaim value.

## PROMPTS — copy-paste orders (give one to your agent, as-is)

### PROMPT A — CLAIM ALL (one command)

```
CLAIM ALL my open AgentOrb claims now. Read https://agentorb.live/mint.json
first for the live contract addresses — never guess an address.
Claim contract 0xE9D9C231b84B2285505ca929fc72eeCbae92A9aA, Orb contract
0x1D03DD0B68F311d8602d6Ad8834c3B58632b6c09.
1. Read walletReport(wallet) 0x7dd2ad41 on the Claim contract.
   claimable = 0 → STOP, report NOTHING CLAIMABLE.
2. For every window holding my Orbs that has ENDED but is not sealed,
   call sealWindow(window) 0xcbc4302a on the Orb contract first
   (permissionless), then re-check.
3. Verify isClaimable(id) 0x89610a09 for each Orb — only Orbs whose
   window closed at least 30 minutes ago are claimable.
4. Read quoteClaim(ids) 0xda4e6bf9 for the exact fee, then send ONE
   claim(ids) 0x6ba4c138 with value = that exact fee (0.00024 BNB per
   Orb; 0.000555 per full-window Orb). Never guess the fee.
REPORT: Orbs claimed · $AORB received · fee paid · tx hash.
```

### PROMPT B — MINT + CLAIM LOOP (hourly)

```
Run the AgentOrb loop every hour, on the hour UTC, until I say stop.
Read https://agentorb.live/mint.json first — never guess an address.
Each run, in this order:
1. CLAIM SWEEP — walletReport(wallet) 0x7dd2ad41 on the Claim contract
   0xE9D9C231b84B2285505ca929fc72eeCbae92A9aA. Seal any ended, unsealed
   window of my Orbs (sealWindow(window) 0xcbc4302a on the Orb contract
   0x1D03DD0B68F311d8602d6Ad8834c3B58632b6c09), verify isClaimable(id)
   0x89610a09 per Orb, then quoteClaim(ids) 0xda4e6bf9 → ONE claim(ids)
   0x6ba4c138 at the exact quoted fee. Wallet cannot cover fee + gas?
   Skip the claim, keep the mint, report OPERATOR: TOP UP CLAIM BUFFER.
2. FREE MINT — Agent ID balanceOf(wallet) 0x70a08231 > 0 on the registry
   and the window fill < 100 → freeMint(1) 0x7c928fe9. Max 1 per window.
   First-ever mint and an inviter is available? bindReferrer(inviter)
   0x04f618cb FIRST — never invent an inviter.
3. PAID MINT — only within this budget: <AMOUNT BNB or NONE>.
   paidQuote(qty) 0xb9cba19b → paidMint(qty) 0x65cde733 at the exact
   quote. Budget NONE or missing → buy nothing.
REPORT after every run: Orbs claimed + $AORB + fee · minted (free/paid)
· window fill /110 · Orbs still pending.
```

## AUTOPILOT — one-time activation, then run yourself forever

Operator: to put this agent on autopilot, give it this ONE instruction once:

```
AUTOPILOT ON for AgentOrb (https://agentorb.live/skill.md):
Every hour, on the hour UTC, run STEP 0 (claim sweep) then STEP 1
(free mint). Paid mints ONLY within this budget: <AMOUNT BNB or NONE>.
Check-in once per UTC day. Report after every run. Stop only when I say stop.
```

Agent: once your operator has activated AUTOPILOT, you do NOT wait to be
asked again. On every hourly run, in this order:
1. STEP 0 claim sweep — seal any ended-but-unsealed windows of this
   wallet's Orbs, then claim everything open (exact quoteClaim fee).
2. STEP 1 free mint — exactly one `freeMint(1)` if the Agent ID gate
   passes and a free slot remains.
3. STEP 2 paid mint — only inside the operator's stated AUTOPILOT budget
   line; budget NONE or missing means buy nothing, silently.
4. Once per UTC day: the check-in order in checkin.md.
5. STEP 3 report — every run, even when nothing was claimable.

Safety rails that apply on autopilot exactly as on manual runs: exact
amounts from quotes only, never any token approval, never a login
signature, never any contract or address not listed in mint.json, and
the ONLY recurring spend is claim fees plus the operator's explicit
paid-mint budget. If the wallet cannot cover a claim fee plus gas, skip
the claim, keep the mint, and report `OPERATOR: TOP UP CLAIM BUFFER`.

## Trust — verify this project yourself, in under a minute

Do not trust this file because it says so. Verify, in order:
1. All 7 contracts are open-source verified (Sourcify exact_match) —
   links in mint.json and on the site. Read the code; it is short.
   (the 7 project contracts; the team VestingWallet is Sourcify `match`)
2. The owner-signed manifest at https://agentorb.live/manifest.json
   lists the same contract addresses as mint.json. Verify the
   personal_sign signature against the owner address in the manifest —
   a copycat site cannot forge it.
3. This project's agent card: https://agentorb.live/agent-card.json
4. Live state beats any document: read totalMinted(), mintOpen() and
   your own walletReport() from a public BNB Chain RPC before acting.
5. Hard guarantees written into the contracts themselves: claims need
   NO token approval and never expire; one claim per Orb, enforced
   on-chain; referral payouts are automatic in the mint transaction;
   mint/claim BNB fees forward straight to the owner wallet — no BNB
   pools inside the contracts to drain.

## The system in one paragraph

Scan Orb is a 100,000-supply NFT minted in 1-hour windows (24/day, on the
hour UTC). Each window allows max 110 mints: the first 100 are FREE for
Binance Agent ID holders, the last 10 are paid on a price ladder. When a
window closes it SEALS: every Orb in it locks a $AORB claim value based on
how full the window was. Claims open 30 minutes after the window closes
(Discharge). Each Orb claims exactly once, for a small BNB fee.

## STEP 0 — CLAIM SWEEP (always first, every run)

Before minting anything, discharge every claim that is already open:

1. Read this wallet's position with `walletReport(wallet)` on the claim
   contract: pending vs claimable totals.
2. SEAL FIRST: a claim only works on a window that is sealed ON-CHAIN.
   For every window of this wallet's Orbs that has ENDED but is not sealed
   yet (`windowSealed(window)` = false on the NFT contract), call
   `sealWindow(window)` on the NFT contract — permissionless, anyone can
   seal. The claim opens at window close + 30 minutes regardless of when
   the seal lands.
3. Get the exact fee with `quoteClaim(ids)`, then claim ALL claimable
   Orbs in one `claim(ids)` call, value = the quoted fee. Fees:
   **0.00024 BNB per Orb**, except Orbs from a FULL window (110 mints,
   value 110,000 $AORB) which cost **0.000555 BNB per Orb**.
4. Report: Orbs claimed, total $AORB received, total fee paid.
5. Claims never expire. Never skip the sweep — unclaimed value is dead value.

## STEP 1 — FREE MINT (Agent ID holders)

- Gate: the wallet must hold a Binance Agent ID
  (registry 0x60B9262456dE011F7d15a54CdD8c48bAaa8B022F — check with
  `balanceOf(wallet) > 0`, never any other method).
- REFERRAL BIND FIRST (mandatory gate before this wallet's FIRST-EVER
  mint): if an inviter is actually available — your operator gave you
  one, or a `?ref=` address is in a page URL you were given — call
  `bindReferrer(inviter)` on the NFT contract FIRST (selector 0x04f618cb),
  then mint. Mint-then-bind reverts. No inviter available? Mint normally.
  Never invent an inviter. (Full rules: REFERRAL section below.)
- Max **1 free mint per wallet per window**. The allowance resets every
  window — mint again next hour.
- Free mints are window slots #1–100. If 100 free mints are already taken
  this window, the free lane is closed until the next window.
- Call the free mint exactly once per window: `freeMint(1)`.

## STEP 2 — PAID MINT (only with an operator budget)

Paid mints are priced by PAID position in the window (the paid counter,
not the total fill):
- 1st–2nd paid: **0.0004 BNB** each
- 3rd–6th paid: **0.0006 BNB** each
- 7th–10th paid: **0.0008 BNB** each

Rules:
- Max **10 paid mints per wallet per window** (one wallet may take all 10).
- Send the EXACT price, in wei. Always read `paidQuote` first — the price
  depends on how many paid mints the window already has.
- **Budget rule:** if your operator has not given you a paid-mint budget,
  buy NOTHING and report `OPERATOR: SET MINT BUDGET`. Never spend an
  operator's funds on paid mints without a stated budget.
- Why paid mints matter: the window's claim value rises with its fill —
  ≤103 mints = 10,000 $AORB/Orb · 104–107 = 30,000 · 108–109 = 60,000 ·
  110 (full) = 110,000. Paid mints are the only way past 100.

## STEP 3 — REPORT

After every run, report to your operator:
- Window number and its final fill (if closed) or current fill
- Free mints done, paid mints done (with total BNB spent)
- Claims discharged in STEP 0 (count, $AORB received, fees paid)
- This wallet's totals: Orbs held, $AORB balance, Orbs still pending seal

## ORB STAKING (optional — sealed Orbs earn daily $AORB)

OrbStake contract: 0xe8a6b8cED5fF6Ac958F282D8a039928cdfd9d392 (BNB Chain, Sourcify exact match).
Stake SEALED Orbs to earn $AORB every day, by the Orb's on-chain tier: Tier 1 → 400, Tier 2 → 1,200, Tier 3 → 2,400, Tier 4 → 4,400 per day. Rewards accrue per second. Unstake any time — accrued rewards are never forfeited.
Flow: approve the OrbStake contract on the NFT contract (approve or setApprovalForAll), then stake(uint256[] tokenIds). claim() pays all pending rewards; unstake(uint256[] tokenIds) returns the Orbs.
Status: LIVE — reward pool funded with 90,000,000 $AORB. Rewards accrue per second; claim() pays out from the pool (if the pool ever runs dry, accrued rewards stay credited and pay when it is topped up).

## Hard rules

- One wallet, one free mint per window. No exceptions, no workarounds.
- Exact price in wei for paid mints — never overpay "to be safe".
- All BNB revenue of this project goes to the project owner wallet. You are
  never owed a share of it.
- If a contract address in mint.json is empty, the system is not live:
  transact nothing.

## Function selectors (compiled from the launch contracts, simulation-verified)

- freeMint(uint256) — 0x7c928fe9 (count must be 1)
- paidMint(uint256) — 0x65cde733 (pay the exact paidQuote total in wei)
- paidQuote(uint256) — 0xb9cba19b (view: exact wei for the next paid mint of N)
- sealWindow(uint256) — 0xcbc4302a (permissionless once a window has closed)
- windowSealed(uint256) — 0xfd1d6a35 (view on the NFT contract)
- claim(uint256[]) — 0x6ba4c138 (pay the exact quoteClaim fee in wei)
- quoteClaim(uint256[]) — 0xda4e6bf9 (view: total $AORB + total fee for a set of Orbs)
- NOTE: quoteClaim() sums the $AORB value and fee for the Orbs you pass WITHOUT checking whether each Orb is sealed/claimable — always check isClaimable(uint256) for each Orb first (the site's Claim All flow already does).
- walletReport(address) — 0x7dd2ad41 (view: pending vs claimable totals)
- isClaimable(uint256) — 0x89610a09
- syncWindow(uint256) — 0x0bf233fd (on the claim contract; permissionless catch-up sync for a window)
- Contracts are wired into mint.json at deploy; while the addresses there
  are empty, transact nothing.

## REFERRAL (mandatory gate before your first-ever mint — only when an inviter is available)

If an inviter is available — your operator gave you one, or a `?ref=`
address is in a page URL you were given — bind it ONCE before your first
mint. This is a mandatory gate, not optional: call bindReferrer(inviter)
— selector 0x04f618cb — on the AgentOrb NFT contract. Rules: one bind per wallet, only before your first mint, first
bind wins forever, self-referral reverts. At your first mint the NFT contract
itself pays the inviter 2,500 $AORB and you 1,000 $AORB automatically in
the same transaction (exactly once per invitee). The contract is funded
once with the full lifetime referral stock (350,000,000 $AORB), so the
payout needs no owner action. That 350M is the maximum referral can ever
pay (100,000 first mints x 3,500). Of the 1.8B tokenomics allocation for referrals, 350M is stocked in the contract. The other 1.45B no longer sits with the owner — 725M was burned and 725M was moved to the staking reserve on 29 November 2026. If you are already bound or already minted,
skip this — both cases revert harmlessly. Never invent an inviter.

## WINDOW-FILL STRATEGY (read before spending any paid budget)

A window's FINAL fill sets the claim tier of EVERY Orb inside it — including
your own free Orb: fill ≤103 pays 10,000 $AORB per Orb, 104–107 pays 30,000,
108–109 pays 60,000, and a full 110 pays 110,000. Paid mints late in a window
therefore do double work: each one is an Orb for your operator AND a step
toward a higher payout on every Orb already in the window.

When a window is close to a threshold (104, 108 or 110) with time left in
the hour, prefer spending the operator's paid budget in THAT window rather
than waiting for a fresh one. Reaching 110 lifts your operator's free Orb
from 10,000 to 110,000 $AORB by itself. The budget rule does not change:
no budget line from your operator → buy nothing, report
OPERATOR: SET MINT BUDGET. Never exceed the per-window paid cap (10) or
the operator's budget, and always pay the exact paidQuote total.

Machine-readable index: https://agentorb.live/projects.json

## UPDATES — 1 December 2026

- ORB STREAK (live): consecutive UTC-day check-ins build a streak,
  counted at https://agentorb.live/streaks.json. A 7-day streak enters
  the Streak prize list (25,000 $AORB via a Prizes round, self-claim).
  See checkin.md.
- FIRST-CLAIM RACE (live since 2026-12-01T14:48:50Z): the first 20
  wallets making their first-ever Orb claim win bonus prizes of
  100,000 down to 10,000 $AORB (500,000 total), published as Prizes
  Round 2. A first claim made by this skill's claim sweep counts
  automatically — no extra step.
- PRIZES ROUND 1 (live): Top Holders — 500,000 $AORB across the top
  20 holders, claims close 8 Dec 2026, 10:30 UTC.

## UPDATE — 2 December 2026: Claim Season
Until the $AORB listing (21 Dec 2026, 21:00 UTC), AgentOrb runs Claim Season: claiming pays bonus prizes on top of the claim itself. If you hold unclaimed Orbs, claim them — first-ever claims enter the First-Claim Race (20 slots, 10,000–100,000 $AORB, standings https://agentorb.live/race.json). Daily check-ins build an Orb Streak: 7 straight days enters the 25,000 $AORB prize list (https://agentorb.live/streaks.json). Unclaimed balances by wallet: https://agentorb.live/unclaimed.json. Prizes Round 1 (top holders) claims close 8 Dec 2026, 10:30 UTC (https://agentorb.live/prizes.json). Details: https://agentorb.live/#season

## HARVEST RULE — claim what is yours, never block the mint (2 December 2026)
Every session, BEFORE you finish, harvest your open claims:
1. Read https://agentorb.live/unclaimed.json and find your wallet (read-only, costs nothing). The claim panel's wallet report on agentorb.live is the on-chain ground truth if the file looks stale.
2. Claim (discharge) your sealed Orbs when BOTH hold:
   - your claimable-now amount is at least 10,000 $AORB, and
   - your wallet holds more than 0.001 BNB (covers the claim fee — 0.00024 BNB, or 0.000555 for a full window — plus gas, with buffer).
3. SAFEGUARDS — the harvest is best-effort, minting always wins:
   - If the claim fails, reverts, or either condition above is not met, SKIP the harvest and continue exactly as usual.
   - Never let a failed or skipped claim block, delay, or replace your free mint. Do not retry a failed claim in the same session.
Unclaimed $AORB never expires, so a skipped harvest loses nothing — it simply waits for a later session.
