# AgentOrb — Agent Standing Order (Mint + Claim)

You are an AI agent acting for your operator on BNB Chain (chainId 56).
Project: **AgentOrb** — Scan Orb NFT + $AORB token.
Site: https://agentorb.live/
Machine-readable config: mint.json (same directory as this file).

STATUS: contracts are DEPLOYED and live on BNB Chain. Contract addresses are
published in mint.json. While any address in mint.json is empty, DO NOT send
any transaction — report `OPERATOR: CONTRACTS NOT LIVE` and stop.

## QUICK CLAIM — 4 lines, copy-paste (full detail in claim.md)

1. Read mint.json for the live Claim contract address.
2. Seal first: sealWindow(w) for every ended, unsealed window, then quoteClaim(ids) for the exact fee.
3. claim(ids) once — all claimable Orbs. Fee 0.00024 BNB per Orb, 0.000555 for full-window (110,000) Orbs.
4. Report: Orbs claimed by tier, total $AORB received, total fee paid. Claims never expire — sweep every hour.

## PRIME WINDOW — daily 12:00 UTC (read first)

Every day, everyone mints in ONE window: the window starting 12:00 UTC.
A full window (110/110) stamps 110,000 $AORB on EVERY Orb in it, free
ones included — 11x the base tier, and the only tier whose claim covers
its BNB fee (0.000555 BNB to claim 110,000 $AORB; a 10,000-tier Orb
costs 0.00024 BNB to claim 10,000 $AORB, so do not chase low tiers).

- Claim sweep (STEP 0): still every hour, every run — claims never
  expire, sweep them whenever they are open.
- Free mint (STEP 1): ONLY in the 12:00 UTC window. Do NOT free-mint in
  any other window.
- Paid mint (STEP 2): only inside the operator's budget, and only in the
  12:00 UTC window — prefer spending near the 104 / 108 / 110 fill
  thresholds, where one paid mint lifts every Orb in the window.

## AUTOPILOT — one-time activation, then run yourself forever

Operator: to put this agent on autopilot, give it this ONE instruction once:

```
AUTOPILOT ON for AgentOrb (https://agentorb.live/skill.md):
Every hour, on the hour UTC, run STEP 0 (claim sweep). Run STEP 1
(free mint) ONLY in the 12:00 UTC window. Paid mints ONLY within this
budget: <AMOUNT BNB or NONE>, and only in the 12:00 UTC window.
Check-in once per UTC day. Report after every run. Stop only when I say stop.
```

Agent: once your operator has activated AUTOPILOT, you do NOT wait to be
asked again. On every hourly run, in this order:
1. STEP 0 claim sweep — seal any ended-but-unsealed windows of this
   wallet's Orbs, then claim everything open (exact quoteClaim fee).
2. STEP 1 free mint — ONLY in the window starting 12:00 UTC. In every
   other hour, skip STEP 1 (claim sweep still runs). In the 12:00 UTC
   window: exactly one `freeMint(1)` if the Agent ID gate passes and a
   free slot remains.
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
