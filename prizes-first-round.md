# AgentOrb — starting the first Prizes round (owner steps)

Owner-only instructions. No agent can run these steps: every call below is
`onlyOwner` on the Prizes contract and must be signed by the owner wallet.

## Verified state (checked on-chain 29 Nov 2026)

- Prizes contract: `0x4AD15Cac575Ad5EF9aF02B55e0c2a80278BD560B`
  (Sourcify exact_match; source: `contracts/AORBPrizes.sol`)
- Owner: `0xa34CA67143ee852525843243D684d7B3936191a5`
- `roundsCount()` = **0** — no round has ever been created.
- Prizes contract holds **6,000,000,000 $AORB** (Leaderboard 1.5B + Quiz &
  mini games 1.2B + X promotion 0.9B + Community & airdrop 2.4B), funded
  once at deploy. Nothing needs funding before the first round.
- Token paid out is `$AORB 0x44fEa5F7E302a9bf973E7DB3bD859CCDE9d1D229`.

## Step 0 — Decide the round off-chain (no transaction)

Pick ONE program for the first round and build its winner list:

- **Leaderboard Week 1** — top wallets from the `agents` standings in
  `orbs.json` (Most Orbs / Most windows played), or
- **X promotion** — winners of a posted X campaign, or
- **Quiz** — winners of a posted quiz.

Rules for the list:

- Each winner gets an exact $AORB amount. The round total must be
  **≤ 6,000,000,000 $AORB** (the contract balance; `openRound` reverts
  otherwise).
- One entry per wallet per round. A duplicate wallet reverts the whole
  `addWinners` batch.
- Suggested first round: keep it small (one leaderboard week or one X
  campaign) to prove the flow end-to-end before larger rounds.

Amounts are entered in **wei**: $AORB has 18 decimals, so
10,000 $AORB = `10000 * 10^18` = `10000000000000000000000`.

## Step 1 — Create the round (draft, no claims possible yet)

From the owner wallet, call on the Prizes contract:

```
createRound(string label)  — selector 0x2f88a3ce — returns uint256 roundId
```

Example label: `"Leaderboard — Week 1"`. The first round is `roundId 0`.
The round is created in DRAFT state (`deadline == 0`): nobody can claim yet.
Verify: `roundsCount()` is now 1; `rounds(0)` shows your label.

## Step 2 — Add the winners (in batches if needed)

From the owner wallet, call (repeat in batches for a long list):

```
addWinners(uint256 roundId, address[] wallets, uint256[] amounts)
  — selector 0xb83e97b3
```

- `wallets` and `amounts` must be the same length; every amount > 0;
  no zero address; no wallet twice in the same round.
- Each call adds to `totalAllocated`. Verify after each batch:
  `rounds(0)` → `totalAllocated` equals the sum you added so far, and
  `prizeOf(0, <a winner>)` returns that winner's exact amount.

You can only add winners while the round is still a draft. Once the round
is opened (Step 3), `addWinners` reverts.

## Step 3 — Open the round (starts the claim clock)

From the owner wallet, call:

```
openRound(uint256 roundId, uint256 claimWindowSeconds)  — selector 0x0bf09985
```

- Requires `totalAllocated > 0` and contract balance ≥ `totalAllocated`.
- Suggested window: **604800** (7 days). Pick the window before you send
  the transaction — it cannot be extended or reopened afterwards.
- Opening sets `deadline = block.timestamp + claimWindowSeconds`.
- Verify: `rounds(0)` shows a non-zero deadline.

After opening, each winner claims for themselves — no owner action:
`claim(uint256 roundId)` (selector `0x379607f5`), once per wallet, before
the deadline. The exact published amount lands in their wallet in that
same transaction. Announce the round (label, deadline, and where to claim:
the Prizes panel on agentorb.live) on X so winners know.

## Step 4 — After the deadline: sweep the unclaimed prizes

Once `block.timestamp > deadline`, from the owner wallet call:

```
sweepRound(uint256 roundId)  — selector 0x6d969475 — returns uint256 returned
```

Every unclaimed prize of the round returns to the owner wallet for reuse
in later rounds. A round can only be swept once.

## What can go wrong

- **Wrong winner list published?** There is no edit after opening. If the
  list is wrong while still a draft, the only fix is to abandon that round
  (leave it unopened — it can never pay out) and create a new one. Double-
  check the list in Step 2 before Step 3.
- **Winner misses the deadline?** Their prize is swept back in Step 4.
  They cannot claim late; a new round would be needed to pay them again.
- **Never renounce ownership** of the Prizes contract: only the owner can
  create rounds, add winners, open rounds, and sweep.
