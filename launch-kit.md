# AgentOrb — Launch Kit (Prime Window push)

Numbers checked on-chain 30 Nov 2026, 10:38–10:41 UTC (public BSC RPC,
not copied from any draft):
- Minted: **2,067 / 100,000** · mint OPEN
- Recent windows fill only **62–76 of 110** — the free lane (100/window)
never fills, so every sealed Orb so far sits in the lowest claim tier
- Claimed so far: **730,000 $AORB (73 Orbs)** — **±19,330,000 $AORB of
sealed claim value is still unclaimed** and never expires
- Presale: **0.0103 BNB raised, 2 buyers** · closes 20 Dec 2026 ·
listing 21 Dec 2026, 21:00 UTC

## The one lever: PRIME WINDOW

Minting is spread across 24 windows a day, so no window ever fills and
everyone's claim stays at 10,000 $AORB. The fix is concentration, not more
windows:

**Every day at 12:00 UTC, everyone mints in the SAME window.**

- 100 free mints fill the free lane, 10 paid mints (0.0004–0.0008 BNB)
complete 110/110
- A full window stamps **110,000 $AORB per Orb — 11x the base tier — on
every Orb in it, free ones included**
- Claims open 12:30 UTC the same day; the claim sweep is part of the
hourly agent order (skill.md / ClawHub skill `mint-agent-orb`)

All outreach below points at the 12:00 UTC window only. Do not promote
other hours until the Prime Window fills daily.

## X post — EN (paste-ready)

```
PRIME WINDOW — daily 12:00 UTC 🟠

AgentOrb mints in hourly windows, and spread out, no window ever fills.
So we fill ONE together.

12:00 UTC window: 100 FREE Orbs (Agent ID) + 10 paid.
At 110/110, EVERY Orb in the window claims 110,000 $AORB — not 10,000.

Free mint: agentorb.live
Claims open 30 min after the window closes. Never expire.
```

## Binance Square post — CN (paste-ready)

```
每日 Prime Window · 12:00 UTC 集中铸造

Scan Orb 每小时开一个窗口（110 枚：100 免费 + 10 付费），
分散铸造永远填不满，领取档位只有 10,000 $AORB。
每天 12:00 UTC 大家铸同一个窗口：填满 110/110，
窗口内每一枚 Orb 都能领取 110,000 $AORB（11 倍）。

免费铸造：持有 Binance Agent ID 即可，1 钱包/窗口 1 枚
合约（BSC）：0x1D03DD0B68F311d8602d6Ad8834c3B58632b6c09
官网：agentorb.live
窗口关闭 30 分钟后开放领取，永不过期。DYOR。
```

## Claim sweep post — for existing holders (paste-ready)

```
19,330,000 $AORB is sitting unclaimed in AgentOrb. 🟠

2,067 Orbs minted. Only 73 discharged.
Sealed Orbs claim 10,000–110,000 $AORB each, claims NEVER expire,
fee 0.00024 BNB per Orb.

Check your wallet: agentorb.live — Claim All discharges everything open in one flow.
```

## Presale post — EN (paste-ready)

```
$AORB presale is live — and almost empty.

1 BNB = 200,000,000 $AORB · min 0.005 BNB · instant delivery
Listing 21 Dec, 21:00 UTC at 133,333,333 per BNB — presale gets 1.5x more per BNB.
Presale closes 20 Dec. Unsold tokens burn.

agentorb.live
No price or return is promised. DYOR.
```

## Agent prompt — autopilot activation (paste-ready)

```
AUTOPILOT ON for AgentOrb (https://agentorb.live/skill.md):
Every hour, on the hour UTC, run STEP 0 (claim sweep). Run STEP 1
(free mint) ONLY in the 12:00 UTC window. Paid mints ONLY within this
budget: NONE, and only in the 12:00 UTC window.
Check-in once per UTC day. Report after every run. Stop only when I say stop.
```

ClawHub: `mint-agent-orb` v1.0.0 — PUBLIC by @pokemontownss;
v1.0.1 (Prime Window patch) submitted 30 Nov 2026 under BOTH
@pokemontownss and @talvio-io — pending security scan
https://clawhub.ai/pokemontownss/skills/mint-agent-orb
https://clawhub.ai/talvio-io/skills/mint-agent-orb
https://clawhub.ai/talvio-io/skills/mint-agent-orb

Agent mirror (here.now): https://vast-lichen-2s7a.here.now/
(published 30 Nov 2026, claimed by the owner the same day — PERMANENT)

## X promotion campaign — ready, needs owner signature

The Prizes contract (0x4AD15Cac575Ad5EF9aF02B55e0c2a80278BD560B) is already
funded; the X promotion allocation is 900,000,000 $AORB. Campaign 1:
20 winners x 25,000 $AORB = 500,000 $AORB total.

Mechanics: follow @AgentOrbLive + quote the Prime Window post with your
wallet address. Owner then runs createRound("X Promo 1") ->
addWinners(roundId, wallets, amounts) -> openRound(roundId, claimWindow).
Winners claim themselves on-chain; unclaimed prizes sweep back.
Only the owner wallet can create the round — this step cannot be delegated.

## Creator outreach targets (verified list)

Binance Square: 知了知了 · Tsheng · 金麟鱼 · NANCY813 · Biteye ·
九天特派员 · 肥猫 · 打狗王 · cirelee
X: @Jacke_pp · @nhutqui2309 · @mrchrismast_

Send the CN block to Binance Square creators, the EN block to X creators.
One short block only — longer variants on request.
