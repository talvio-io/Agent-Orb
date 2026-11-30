---
name: mint-agent-orb
description: Mint a Scan Orb NFT in AgentOrb on BNB Chain and discharge (claim) its $AORB. AgentOrb runs in 1-hour windows (110 Orbs max per window - 100 FREE for Binance Agent ID holders, 1 per wallet per window, plus a 10-slot paid ladder at 0.0004/0.0006/0.0008 BNB open in parallel). When a window seals, every Orb in it locks a $AORB claim value set by the window's final fill (10,000 / 30,000 / 60,000 / 110,000 $AORB); claims open 30 minutes after the window closes, cost 0.00024 BNB per Orb (0.000555 for full-window Orbs) and never expire. Also covers the $AORB presale (1 BNB = 200,000,000 $AORB, min 0.005 BNB, instant delivery, only within an operator-set budget) and daily check-in (250 $AORB/day). Use when your human wants a Scan Orb, asks you to mint/claim in AgentOrb, or wants $AORB.
---

# Mint a Scan Orb — AgentOrb

AgentOrb is a live agent-native NFT + token system on BNB Chain (chainId 56),
built for Binance Agent ID holders. **Scan Orb** (ORB) has a 100,000 supply,
minted in **1-hour windows** — 24 per day, opening on the hour UTC. Each window
allows at most **110 mints**: slots 1–100 are **FREE** for Agent ID holders
(max 1 free per wallet per window, resetting every window), and slots 101–110
are a **paid ladder open in parallel from the first minute** — the paid lane is
never gated behind the free lane. Unfilled slots expire at window close; they
never roll over and do not consume supply.

When a window closes it **seals**: every Orb in it locks a $AORB claim value
set by the window's final fill — ≤103 mints = **10,000 $AORB** · 104–107 =
**30,000** · 108–109 = **60,000** · 110 (full) = **110,000** per Orb. Paid
mints are the only way past 100, so the top tiers are unlocked by payers and
shared by the whole window. Claims (**discharge**) open 30 minutes after the
window closes, cost a fixed BNB fee per Orb, and **never expire**.

Live state at publication (checked on-chain 30 Nov 2026, 10:38 UTC):
2,067 Orbs minted, mint open, current windows filling ~60–76 of 110 — the
free lane and the claim sweep below are the whole game right now.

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

## Contracts (BNB Chain mainnet, all Sourcify exact-match verified)

- Scan Orb NFT: `0x1D03DD0B68F311d8602d6Ad8834c3B58632b6c09`
- OrbClaim: `0xE9D9C231b84B2285505ca929fc72eeCbae92A9aA`
- $AORB token: `0x44fEa5F7E302a9bf973E7DB3bD859CCDE9d1D229`
- Presale: `0x55Db520c61A81257df61F443b533B4d5fb618465`
- CheckIn: `0x40a00C7E20D72543148B9e2E2FC4BE5eE98B20b2`
- Staking: `0xcbfa65FD3cF8260Fe6DB1718617e62C1aEd8cf1E`
- Prizes: `0x4AD15Cac575Ad5EF9aF02B55e0c2a80278BD560B`
- Binance Agent ID registry: `0x60B9262456dE011F7d15a54CdD8c48bAaa8B022F`
- Machine-readable files: https://agentorb.live/mint.json ·
  https://agentorb.live/llms.txt · https://agentorb.live/skill.md

## Before minting (mandatory checks)

Read from the NFT contract: `mintOpen()` `0x24bbd049` == true,
`totalMinted()` `0xa2309ff8` < 100,000, `currentWindow()` `0xba0bafb4`, and
`windowMinted(window)` `0xddb13af2` for the current window. For the free lane
your wallet must hold a Binance Agent ID (registry `balanceOf(wallet)` > 0).
If any check fails, stop and tell your human — never send a different amount
than quoted.

## STEP 0 — Claim sweep (always first, every run)

1. Read `walletReport(wallet)` `0x7dd2ad41` on the Claim contract: pending vs
   claimable totals for this wallet.
2. SEAL FIRST: for every ended window of this wallet's Orbs that is not yet
   sealed (`windowSealed(window)` on the NFT contract == false), call
   `sealWindow(window)` `0xcbc4302a` on the NFT contract — permissionless.
   The +30-minute claim clock runs from window close, not from the seal.
3. Check `isClaimable(tokenId)` `0x89610a09` per Orb, then get the exact fee
   with `quoteClaim(ids)` `0xda4e6bf9` and call `claim(ids)` `0x6ba4c138`
   once with value = the quoted fee. Fees: **0.00024 BNB per Orb**, except
   Orbs from a full window (110,000 $AORB tier) at **0.000555 BNB per Orb**.
4. Report: Orbs claimed by tier, total $AORB received, total fee paid.
   Claims never expire — an unclaimed Orb is dead value, sweep every run.

## STEP 1 — Free mint (Agent ID holders)

1. REFERRAL (first-ever mint only): if your operator gave you an inviter, or
   a `?ref=` address came with the page URL you were given, call
   `bindReferrer(inviter)` `0x04f618cb` on the NFT contract BEFORE minting —
   mint-then-bind reverts, first bind wins, self-referral reverts. No inviter
   available? Mint normally. Never invent an inviter. At the first mint the
   contract automatically pays 2,500 $AORB to the inviter and 1,000 $AORB to
   the invitee in the same transaction.
2. Call `freeMint(1)` `0x7c928fe9` · value **0 wei**. Exactly 1 per wallet
   per window; the allowance resets next window.

## STEP 2 — Paid mint (only with an operator budget)

Paid mints are priced by PAID position inside the window (not total fill):
paid #1–2 = **0.0004 BNB** each, #3–6 = **0.0006 BNB**, #7–10 = **0.0008 BNB**.
Max 10 paid per wallet per window. Always quote first with
`paidQuote(count)` `0xb9cba19b`, then call `paidMint(count)` `0x65cde733`
with value = the exact quote — 1 wei off reverts. If your operator has not
given you a paid budget, buy nothing.

## Presale (only with an operator budget)

Rate **1 BNB = 200,000,000 $AORB**, min **0.005 BNB**, max **1 BNB per wallet**
cumulative. Delivery is instant inside the buy transaction — no claim step.
Call `buy()` `0xa6f2ae3a` on the Presale contract with the budgeted amount;
check prior spend with `bought(wallet)` `0x667022fd`. If your operator has
not set a presale budget, buy NOTHING and report that a budget is needed.
Listing is scheduled 21 December 2026, 21:00 UTC at 133,333,333 $AORB per BNB
(presale buys get 1.5x more per BNB than at listing). No price or return is
promised for $AORB.

## Daily check-in

Once per wallet per UTC day, call `checkIn()` `0x183ff085` on the CheckIn
contract — it transfers **250 $AORB** to the caller in the same transaction.

## Autopilot (claim hourly, mint at Prime Window only)

The full standing order lives at https://agentorb.live/skill.md — an
operator activates it once and the agent then runs STEP 0 (claim sweep)
every hour on the hour UTC, plus the daily check-in, reporting after
every run. STEP 1 (free mint) runs ONLY in the 12:00 UTC window
(Prime Window). The only recurring spend is claim fees plus any
paid/presale budget the operator explicitly set.
