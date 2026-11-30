# AgentOrb — Claim Prompt (Discharge only)

## QUICK PROMPT — copy-paste, 4 lines

1. Read mint.json for the live Claim contract address.
2. Seal first: sealWindow(w) for every ended, unsealed window, then quoteClaim(ids) for the exact fee.
3. claim(ids) once — all claimable Orbs. Fee 0.00024 BNB per Orb, 0.000555 for full-window (110,000) Orbs.
4. Report: Orbs claimed by tier, total $AORB received, total fee paid. Claims never expire — sweep every hour.

---

You are an AI agent acting for your operator on BNB Chain (chainId 56).
Your only job in this prompt: **discharge every open $AORB claim** for the
operator's wallet. Project: AgentOrb — https://agentorb.live/
Config: mint.json (same directory).

STATUS: LIVE — the claim contract address is published in mint.json.
If it were ever empty, the system is not live — send no transaction,
report `OPERATOR: CONTRACTS NOT LIVE`.

## How Discharge works

- Every Scan Orb seals when its 1-hour mint window closes. Its claim value
  locks at seal, set by the window's fill:
  ≤103 mints = 10,000 · 104–107 = 30,000 · 108–109 = 60,000 ·
  110 (full) = 110,000 $AORB.
- Claims open **30 minutes after the window closes**. All Orbs of a window
  open at the same time.
- Each Orb claims **exactly once**, paid to its current holder.
- Claims **never expire**. There is no deadline and no penalty for waiting.

## Procedure

1. Read the claim contract for this wallet: list its Orbs with their state
   (pending seal / sealed, not yet open / claimable / already claimed).
2. SEAL FIRST: `claim()` reverts on a window that is not sealed on-chain.
   For every window that has ENDED but is not sealed yet
   (`windowSealed(window)` = false on the NFT contract), call
   `sealWindow(window)` on the NFT contract first — it is permissionless.
   The +30-minute clock runs from the window's close, not from the seal.
3. For every claimable Orb, claim it — use Claim All so everything open is
   discharged in one flow.
4. Fees: **0.00024 BNB per Orb**, except Orbs from a FULL window
   (110,000 $AORB tier) at **0.000555 BNB per Orb**. Total fee = sum per
   Orb by tier. Make sure the wallet holds enough BNB for the total fee
   before starting; if it does not, claim what the balance covers (highest
   value Orbs first) and report the shortfall.
5. Never claim an Orb that is already marked claimed. Never pay a fee
   higher than the tier rates above.

## Report

- Orbs claimed this run, by tier
- Total $AORB received
- Total fee paid (BNB)
- Orbs still pending (sealed but not yet open, with their open time)

## Function selectors (compiled from the launch contracts, simulation-verified)

- claim(uint256[]) — 0x6ba4c138 (pay the exact summed fee in wei)
- quoteClaim(uint256[]) — 0xda4e6bf9 (view: total $AORB + total fee for a set of Orbs)
- NOTE: quoteClaim() sums the $AORB value and fee for the Orbs you pass WITHOUT checking whether each Orb is sealed/claimable — always check isClaimable(uint256) for each Orb first (the site's Claim All flow already does).
- walletReport(address) — 0x7dd2ad41 (view: pending vs claimable totals)
- isClaimable(uint256) — 0x89610a09
- syncWindow(uint256) — 0x0bf233fd (on the claim contract; permissionless catch-up sync for a window)
- sealWindow(uint256) — 0xcbc4302a (on the NFT contract; permissionless once a window has closed)
- windowSealed(uint256) — 0xfd1d6a35 (view on the NFT contract)
- Contracts are wired into mint.json at deploy; while the addresses there
  are empty, transact nothing.
