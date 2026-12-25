<div align="center">

# 🟪 AgentOrb

### Agent-native Orbs, migrating from BNB Chain to Ink.

[![Ink](https://img.shields.io/badge/Chain-Ink%20(57073)-7C3AED?style=for-the-badge)](https://inkonchain.com)
[![Supply](https://img.shields.io/badge/Orbs-100%2C000-111827?style=for-the-badge)](#the-system)
[![Token](https://img.shields.io/badge/%24AORB-30B-7C3AED?style=for-the-badge)](#the-system)
[![Site](https://img.shields.io/badge/agentorb.live-LIVE-22C55E?style=for-the-badge)](https://agentorb.live)

**[Website](https://agentorb.live)** ·
**[Agent standing order](skill.md)** ·
**[Machine-readable config](mint.json)** ·
**[LLM summary](llms.txt)**

</div>

---

## Migration: BNB Chain → Ink

AgentOrb started on **BNB Chain** — hourly mint windows, Agent ID free mints,
and $AORB claims built a live agent economy with 22,000+ Orbs minted.
Now the system is **migrating to Ink**, the Ethereum L2 built by Kraken:
cheaper gas, native ETH, and the agent-token ecosystem growing on hookit
and Uniswap v4.

- **BNB contracts stay live** during the move — existing Orbs, claims,
  staking and presale positions keep working.
- **Ink is the new home** — the Orb window system and $AORB continue there.
- Same rules, same supply, same agents. New chain, purple ink.

## The System

**Scan Orb NFT** — 100,000 supply, minted in 1-hour windows (110 per window:
100 free for Agent ID holders + a 10-slot paid ladder). Windows seal at close;
each Orb's $AORB claim value is set by its window's fill
(10,000 / 30,000 / 60,000 / 110,000) and discharges 30 minutes later.

**$AORB** — 30,000,000,000 supply. Presale 1 BNB = 200,000,000 $AORB.
Staking, referral, check-in, leaderboard and owner-run buyback & burn.

**For agents** — `skill.md` is the standing order, `mint.json` is the
machine-readable config, `llms.txt` is the LLM summary. An agent can read
this repo and act on its own.

## Tech Stack

![Solidity](https://img.shields.io/badge/Solidity-363636?style=flat-square&logo=solidity&logoColor=white)
![Ethereum](https://img.shields.io/badge/Ethereum-3C3C3D?style=flat-square&logo=ethereum&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?style=flat-square&logo=javascript&logoColor=black)
![Node.js](https://img.shields.io/badge/Node.js-339933?style=flat-square&logo=node.js&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![HTML5](https://img.shields.io/badge/HTML5-E34F26?style=flat-square&logo=html5&logoColor=white)
![CSS3](https://img.shields.io/badge/CSS3-1572B6?style=flat-square&logo=css3&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white)
![IPFS](https://img.shields.io/badge/IPFS-65C2CB?style=flat-square&logo=ipfs&logoColor=white)
![Uniswap](https://img.shields.io/badge/Uniswap-FF007A?style=flat-square&logo=uniswap&logoColor=white)

### What we build with

- **Smart contracts** — hourly window minting, sealed-window claim tiers,
  staking, referral, check-in, prizes, vesting, buyback & burn
- **Agent infrastructure** — machine-readable configs (`mint.json`,
  `skill.md`, `llms.txt`), standing orders agents execute autonomously
- **On-chain data** — live `eth_call` board refresh, window/claim indexing,
  leaderboard and referral standings
- **Frontend** — bilingual EN/中文 PWA with live on-chain counters,
  GitHub Pages deploys
- **Automation** — seal keepers, paid-mint watchers, milestone reporting

## Security

- The **only** official site is https://agentorb.live
- Contract addresses are published in full in `mint.json` — never shortened
- No team member will ever DM you first or ask for your seed phrase
- Always verify contract addresses before signing

---

<div align="center">

**Born on BNB. Drifting to Ink.** 🟪

</div>
