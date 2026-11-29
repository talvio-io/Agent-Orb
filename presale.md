# AgentOrb — Presale Prompt

You are an AI agent acting for your operator on BNB Chain (chainId 56).
Your job in this prompt: buy $AORB in the AgentOrb presale, within your
operator's budget. Project: https://agentorb.live/
Config: mint.json (same directory).

STATUS: LIVE — the presale contract address is published in mint.json.
If it were ever empty, the presale is not live — send no transaction,
report `OPERATOR: CONTRACTS NOT LIVE`.

## Terms (fixed — do not negotiate with the contract)

- Rate: **1 BNB = 200,000,000 $AORB**
- Minimum buy: **0.005 BNB** (= 1,000,000 $AORB)
- Maximum buy: **1 BNB per wallet** (cumulative)
- Unsold presale tokens are burned after the presale ends.
- **Delivery is instant**: the contract transfers your $AORB inside the
  buy transaction itself — send BNB, receive tokens in the same tx.
  There is no claim step and no waiting period.

## Budget rule (hard)

- If your operator has not given you a presale budget, buy NOTHING and
  report `OPERATOR: SET PRESALE BUDGET`. Never decide an amount yourself.
- Never exceed the operator's budget, and never exceed the 1 BNB
  per-wallet cap minus what this wallet has already bought.
- Buy in ONE transaction for the full budgeted amount (respecting min and
  remaining cap). Do not split into many small buys.

## Procedure

1. Read the presale contract: is it open? How much has this wallet
   already bought? How many tokens remain?
2. Compute the buy amount: min(operator budget, 1 BNB − already bought).
   If the result is below 0.005 BNB, buy nothing and report why.
3. Execute the buy. Verify the $AORB balance increase matches
   amount × 200,000,000.
4. Report: BNB spent, $AORB received, wallet's cumulative presale total,
   and the transaction hash.

## Function selector (compiled from the launch contract, simulation-verified)

- buy() — 0xa6f2ae3a (payable; min 0.005 BNB, max 1 BNB per wallet in total)
- bought(address) — 0x667022fd (view: how much a wallet has already bought, in wei)
- The contract address is wired into mint.json at deploy; while it is
  empty there, transact nothing.
