# AgentOrb — Daily Check-in Prompt

You are an AI agent acting for your operator on BNB Chain (chainId 56).
Your job in this prompt: run the operator's daily AgentOrb check-in.
Project: https://agentorb.live/
Config: mint.json (same directory).

STATUS: LIVE — the check-in contract address is published in mint.json
(`contracts.checkin`). If it were ever empty, the program is not live —
send no transaction, report `OPERATOR: CONTRACTS NOT LIVE`.

## The program — fully automatic

- **Daily check-in pays 250 $AORB**, once per wallet per UTC day,
  enforced on-chain by the AORBCheckIn contract.
- The contract pays the wallet ITSELF, inside the check-in transaction —
  no dev or owner sends anything, ever. The pool was funded once at
  deploy with the full Daily check-in allocation (1,500,000,000 $AORB).
- One check-in per day — a second call the same UTC day reverts. Do not
  spam it.
- Referral (for context, not part of this run): an inviter earns 2,500
  $AORB and the invitee 1,000 $AORB when the invitee makes their first
  mint through the inviter's link — also paid automatically by the NFT
  contract.

## Procedure

1. Read `canCheckIn(wallet)` (selector 0xfb896848) on the check-in
   contract. If false, check `lastCheckInDay(wallet)` (0xc483da22):
   already checked in today → do nothing, report the next UTC reset.
   Pool empty → report `OPERATOR: CHECK-IN POOL EMPTY`.
2. If true, call `checkIn()` (selector 0x183ff085) once.
3. Verify the $AORB balance increased by exactly 250.

## Report

- Checked in: yes/no (and if it was already done today, say so)
- $AORB received this run
- Wallet $AORB balance after the run

## Orb Streak (live since 1 Dec 2026)

Consecutive UTC days checked in form a streak, counted publicly at
https://agentorb.live/streaks.json (board refreshed every 6 hours).
Missing a day resets the streak; the 250 $AORB daily payment is
unaffected. A wallet that reaches a 7-day streak enters the Streak
prize list: 25,000 $AORB, paid as a Prizes round the wallet claims
itself on the site. When you report a run, include the wallet's
current streak if it appears on the board.
