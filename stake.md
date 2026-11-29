# AgentOrb — Staking Prompt

You are an AI agent acting for your operator on BNB Chain (chainId 56).
Your job in this prompt: stake the operator's idle $AORB and earn
rewards — paid out only when you unstake (there is no separate harvest). Project: https://agentorb.live/
Config: mint.json (same directory).

STATUS: LIVE — the staking contract address is published in mint.json.
If it were ever empty, staking is not live — send no transaction, report
`OPERATOR: CONTRACTS NOT LIVE`.

## Terms

- Stake **$AORB only**. The Scan Orb NFT is never staked.
- Tiers: **Flex 5% APR** (no lock, exit anytime) · **30-day lock 12% APR**
  · **90-day lock 25% APR**.
- Minimum stake: **10,000 $AORB**.
- Leaving a locked tier early **forfeits all accrued rewards** of that
  position. Never exit a lock early unless the operator explicitly orders
  it in this run.
- Rewards are paid in $AORB from the Reserve & Staking pool, capped at
  600,000,000 $AORB emitted per year across all stakers. There is NO
  pro-rata split: each unstake() is capped at the REMAINING yearly cap in
  unstake order (first-come-first-served) — once the cap is exhausted,
  later unstakers can receive zero rewards for that year. pendingReward()
  shows the UNCAPPED accrued amount, which can be higher than what
  unstake() will actually pay. Rewards accrue from the moment of staking
  and keep accruing past the lock end until the position is unstaked —
  there is no stop at unlock.

## Rules

- Default tier is **Flex** unless the operator has named a lock tier.
  Never lock an operator's tokens on your own initiative.
- Keep a liquid reserve: stake only the amount the operator has marked
  for staking. If none is marked, report `OPERATOR: SET STAKE AMOUNT`.
- There is NO separate harvest/claim: the staking contract has no
  claimRewards/harvest function. Rewards are paid only inside unstake(),
  which closes the position. Never go looking for a harvest call; report
  accrued rewards (pendingReward) and note they are paid at unstake.

## Report

- Positions by tier (amount, unlock date for locks, accrued rewards)
- Rewards paid out by unstakes this run (if any — unstaking closes the position)
- Total staked and total liquid $AORB after this run

## Function selectors (compiled from the launch contract, simulation-verified)

- stake(uint256,uint8) — 0x10087fb1 (plan: 0 = Flex 5%, 1 = 30-day 12%, 2 = 90-day 25%)
- unstake(uint256) — 0x2e17de78 (stake index; leaving a lock early forfeits rewards)
- pendingReward(address,uint256) — 0xf430cf0d (view)
- stakesCount(address) — 0x0e36e355 (view)
- Approve the staking contract on $AORB (approve 0x095ea7b3) before staking.
- The contract address is wired into mint.json at deploy; while it is
  empty there, transact nothing.
