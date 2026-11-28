// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import "@openzeppelin/contracts/token/ERC20/extensions/ERC20Burnable.sol";
import "@openzeppelin/contracts/access/Ownable.sol";

/// @title AgentOrb $AORB — the token of AgentOrb on BNB Chain.
/// Total supply 30,000,000,000, minted once to the owner at deploy.
/// The owner distributes the locked allocations (claim pool 12B to the
/// claim contract, presale 3B to the presale contract, staking reserve
/// 1.8B to the staking contract, liquidity 3B paired at listing, the
/// rest to the program wallets). No further minting exists.
contract AORB is ERC20, ERC20Burnable, Ownable {
    uint256 public constant TOTAL_SUPPLY = 30_000_000_000 ether;

    constructor() ERC20("AgentOrb", "AORB") Ownable(msg.sender) {
        _mint(msg.sender, TOTAL_SUPPLY);
    }
}
