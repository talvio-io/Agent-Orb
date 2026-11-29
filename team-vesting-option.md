# AgentOrb — team vesting: OpenZeppelin VestingWallet (EXECUTED 29 Nov 2026)

**EXECUTED 29 Nov 2026 — the VestingWallet option was deployed and funded (see 'Executed: VestingWallet' below). The TimelockController proposal further down was NOT used.**

## Current state (executed 29 Nov 2026)

- Team & operations: **900,000,000 $AORB (3%)**. **810M is locked in VestingWallet `0x595d67D664AB4c3DEdE6075783F85a6277BC02Ca`** (OpenZeppelin VestingWallet v5), vesting linearly over 12 months from **21 Dec 2026 21:00 UTC** (start `1797886800`, duration `31536000`, end `1829422800`). About 67.5M per month becomes available — exactly 66,575,342 after 30 days. `releasable($AORB)` = 0 until the start. Owner (beneficiary) is `0xa34CA67143ee852525843243D684d7B3936191a5`.
- The other **90M (10%)** stays in the owner wallet as the listing tranche — NOT in the vest, NOT code-enforced.
- Owner balance after funding the vest: **3,090,000,000 $AORB** (LP 3B + team 90M).
- The site now says: "TEAM VESTING · 900M · LOCKED IN VESTINGWALLET".

## Executed: VestingWallet (29 Nov 2026)

Deployed and funded by the owner from `agentorb.live/vesting-deploy.html` (OpenZeppelin VestingWallet v5.4.0; creation bytecode + ABI embedded on that page).

| Read | Verified value |
|---|---|
| Contract | `0x595d67D664AB4c3DEdE6075783F85a6277BC02Ca` (code size 3812) |
| `owner()` (beneficiary — VestingWallet has no `beneficiary()`) | `0xa34CA67143ee852525843243D684d7B3936191a5` |
| `start()` | `1797886800` = 21 Dec 2026 21:00 UTC |
| `duration()` | `31536000` = 12 months |
| `end()` | `1829422800` |
| `$AORB` balance in vest | `810,000,000` |
| `releasable($AORB)` | `0` (before start) |
| `vestedAmount($AORB, start+30d)` | `66,575,342` (810M × 30/365, linear) |
| Owner `$AORB` balance after funding | `3,090,000,000` |

Monthly `release($AORB)` withdraws whatever has vested to the owner wallet. Only the owner (beneficiary) can call it. Vesting is linear and continuous, not a monthly lump sum.

## The option NOT used: TimelockController (proposal, superseded)

Deploy an **OpenZeppelin TimelockController** (Contracts v5.x,
`contracts/governance/TimelockController.sol`) and move the 900M team
allocation into it. Every release then needs a public, on-chain scheduled
operation that can only execute after a minimum delay.

### Recommended deployment parameters

| Parameter | Value | Why |
|---|---|---|
| `minDelay` | `2592000` (30 days) | Every release is visible on-chain for at least 30 days before it can execute — long enough for anyone to see it coming |
| `proposers` | `[owner wallet]` | Only the owner can schedule (and cancel) releases |
| `executors` | `[0x0000000000000000000000000000000000000000]` | Anyone can execute a ready operation — releases cannot be quietly blocked |
| `admin` | `0x0000000000000000000000000000000000000000` (zero address) | No backdoor admin: the timelock is self-administered from day one, so role changes must themselves go through a timelocked proposal |

Constructor (OpenZeppelin v5):

```
constructor(uint256 minDelay, address[] proposers, address[] executors, address admin)
```

### Deploy + fund steps (owner wallet only)

1. **Deploy** the TimelockController with the parameters above (Remix with
   `@openzeppelin/contracts` v5, or Foundry). Record the deployed address.
   Verify the source on Sourcify / BscScan so anyone can read it.
2. **Transfer the 900M** to the timelock: from the owner wallet, call
   `transfer(timelockAddress, 900000000 * 10^18)` on the $AORB token
   (`0x44fEa5F7E302a9bf973E7DB3bD859CCDE9d1D229`). Verify:
   `balanceOf(timelockAddress)` = 900,000,000 $AORB.
3. **Announce it**: publish the timelock address, and update the site's
   team wording from "PLANNED — NO TIMELOCK" to "TIMELOCKED" with the
   address and the 30-day delay.

### Releasing team tokens (one release at a time)

Each release is two owner-signed transactions:

1. **Schedule** (selector `0x01d5062a`):
   ```
   schedule(address target, uint256 value, bytes data, bytes32 predecessor, bytes32 salt, uint256 delay)
   ```
   with `target` = $AORB token, `value` = 0, `data` = the calldata for
   `transfer(ownerWallet, amount)` on the token, `predecessor` =
   `0x0000000000000000000000000000000000000000000000000000000000000000`,
   `salt` = a fresh unique value per release (e.g. `keccak256("team-month-1")`),
   `delay` = `2592000` (must be ≥ `minDelay`).
   Example first release (listing tranche): `amount` = 90,000,000 $AORB.
2. **Wait** at least 30 days, then **execute** (selector `0x134008d3`)
   with the exact same parameters:
   ```
   execute(address target, uint256 value, bytes data, bytes32 predecessor, bytes32 salt)
   ```
   The tokens move only when `execute` succeeds. A scheduled operation can
   be cancelled by the proposer before execution.

## What this would prove — and what it would not

**It would prove:**

- The owner cannot move team tokens instantly or silently. Every release
  is a public on-chain operation, visible at least 30 days before it can
  execute.
- The 900M sits in a contract whose rules are public source code, not in
  a wallet that can send at will.

**It would NOT prove:**

- **The schedule.** A timelock enforces a *delay*, not the 10% + 67.5M ×
  12 plan. Any amount can be scheduled after the 30-day delay — including
  the full 900M at once. The monthly cadence would still rest on the
  owner's word, just with 30 days' public notice each time.
- **Safety if the proposer key is compromised.** Whoever holds the owner
  key can schedule releases (still delayed 30 days, and the owner as
  canceller can cancel a malicious schedule — but only while they still
  control the key).
- **Anything about the other owner holdings.** This covers the 900M team
  allocation only — not the LP 3B. (The 1.45B referral excess no longer exists — it was split on 29 Nov 2026: 725M burned, 725M to the staking reserve.)

## Stronger alternative — EXECUTED (this is the one that was deployed)

**EXECUTED 29 Nov 2026 — the VestingWallet described here was deployed and funded; see 'Executed: VestingWallet' above.**

Original text (kept for reference):

## Stronger alternative (if the schedule itself must be enforced)

**OpenZeppelin VestingWallet** (`contracts/finance/VestingWallet.sol`):
`constructor(address beneficiary, uint64 startTimestamp, uint64 durationSeconds)`.
It releases linearly and cannot be rushed — the contract, not the owner,
decides how much is vested at any time. It fits the 810M remainder as one
12-month linear vest (`durationSeconds` = 31,536,000, `startTimestamp` =
listing time); the 90M listing tranche would be a separate direct transfer
at listing, since a linear vest cannot pay a 10% lump sum on day one.
Choose this instead of — not in addition to — the timelock if the goal is
"the schedule is code, not a promise". It has the same deployment
requirement: owner decision, owner wallet, gas.
