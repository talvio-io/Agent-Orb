// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import "@openzeppelin/contracts/access/Ownable.sol";

interface IAgentOrb {
    function ownerOf(uint256 tokenId) external view returns (address);
    function balanceOf(address owner) external view returns (uint256);
    function tokenOfOwnerByIndex(address owner, uint256 index) external view returns (uint256);
    function totalMinted() external view returns (uint256);
    function tokenWindow(uint256 tokenId) external view returns (uint256);
    function windowMinted(uint256 windowId) external view returns (uint256);
    function windowSealed(uint256 windowId) external view returns (bool);
    function windowEnd(uint256 windowId) external view returns (uint256);
}

/// @title OrbClaim — the Discharge contract of AgentOrb.
/// Every Scan Orb claims $AORB exactly once. The value is set by how full
/// its mint window was when the window sealed: fill <=103 -> 10,000,
/// 104-107 -> 30,000, 108-109 -> 60,000, full 110 -> 110,000 $AORB.
/// Claims open 30 minutes after the window closes and never expire.
/// Fee: 0.00024 BNB per Orb, 0.000555 BNB for Orbs of a full window.
/// Fees are forwarded straight to the owner wallet; this contract holds
/// only the $AORB claim pool. The pool is funded with 12,000,000,000
/// $AORB against a worst-case liability of 11,000,000,000.
/// burnExcess() (owner only) burns only what can never be owed: the pool
/// minus live liability minus the maximum future liability of unminted
/// supply — so every unclaimed Orb stays payable forever.
contract OrbClaim is Ownable {
    uint256 public constant CLAIM_DELAY = 1800; // 30 minutes after window close
    uint256 public constant FEE_BASE = 0.00024 ether;
    uint256 public constant FEE_FULL = 0.000555 ether;
    uint256 public constant MAX_PER_ORB = 110_000 ether;
    uint256 public constant MAX_SUPPLY = 100_000;
    address public constant DEAD = 0x000000000000000000000000000000000000dEaD;

    IAgentOrb public immutable nft;
    IERC20 public immutable token;

    uint256 public totalUnclaimedLiability;
    mapping(uint256 => bool) public claimed;
    mapping(uint256 => bool) public windowSynced;

    event Sealed(uint256 indexed windowId, uint256 fill, uint256 valuePerOrb, uint256 liabilityAdded);
    event Claimed(address indexed holder, uint256 indexed tokenId, uint256 value, uint256 feeWei);
    event ExcessBurned(uint256 amount);

    constructor(address nft_, address token_) Ownable(msg.sender) {
        nft = IAgentOrb(nft_);
        token = IERC20(token_);
    }

    function valueForFill(uint256 fill) public pure returns (uint256) {
        if (fill <= 103) return 10_000 ether;
        if (fill <= 107) return 30_000 ether;
        if (fill <= 109) return 60_000 ether;
        return 110_000 ether;
    }

    function feeForFill(uint256 fill) public pure returns (uint256) {
        return fill >= 110 ? FEE_FULL : FEE_BASE;
    }

    /// @notice Called by the NFT contract at seal time; keeps the live
    /// liability exact so burnExcess() can never touch owed tokens.
    function onSeal(uint256 windowId, uint256 fill) external {
        require(msg.sender == address(nft), "only NFT");
        _sync(windowId, fill);
    }

    /// @notice Permissionless catch-up sync for any sealed window.
    function syncWindow(uint256 windowId) public {
        require(nft.windowSealed(windowId), "not sealed");
        _sync(windowId, nft.windowMinted(windowId));
    }

    function _sync(uint256 windowId, uint256 fill) internal {
        if (windowSynced[windowId]) return;
        windowSynced[windowId] = true;
        uint256 v = valueForFill(fill);
        uint256 add = fill * v;
        totalUnclaimedLiability += add;
        emit Sealed(windowId, fill, v, add);
    }

    function claimOpensAt(uint256 tokenId) public view returns (uint256) {
        return nft.windowEnd(nft.tokenWindow(tokenId)) + CLAIM_DELAY;
    }

    function isClaimable(uint256 tokenId) public view returns (bool) {
        uint256 w = nft.tokenWindow(tokenId);
        return nft.windowSealed(w) && !claimed[tokenId] && block.timestamp >= nft.windowEnd(w) + CLAIM_DELAY;
    }

    /// @notice Exact totals for a set of Orbs: $AORB value and BNB fee due.
    function quoteClaim(uint256[] calldata tokenIds) public view returns (uint256 totalValue, uint256 totalFee) {
        for (uint256 i = 0; i < tokenIds.length; i++) {
            uint256 fill = nft.windowMinted(nft.tokenWindow(tokenIds[i]));
            totalValue += valueForFill(fill);
            totalFee += feeForFill(fill);
        }
    }

    /// @notice Discharge Orbs: pay the exact summed fee, receive the summed $AORB.
    function claim(uint256[] calldata tokenIds) external payable {
        require(tokenIds.length > 0, "nothing to claim");
        uint256 totalValue = 0;
        uint256 totalFee = 0;
        for (uint256 i = 0; i < tokenIds.length; i++) {
            uint256 id = tokenIds[i];
            require(nft.ownerOf(id) == msg.sender, "not your Orb");
            require(!claimed[id], "already claimed");
            uint256 w = nft.tokenWindow(id);
            require(nft.windowSealed(w), "window not sealed");
            require(block.timestamp >= nft.windowEnd(w) + CLAIM_DELAY, "claim not open yet");
            if (!windowSynced[w]) _sync(w, nft.windowMinted(w));
            uint256 fill = nft.windowMinted(w);
            uint256 v = valueForFill(fill);
            uint256 f = feeForFill(fill);
            claimed[id] = true;
            totalUnclaimedLiability -= v;
            totalValue += v;
            totalFee += f;
            emit Claimed(msg.sender, id, v, f);
        }
        require(msg.value == totalFee, "exact fee required");
        require(token.transfer(msg.sender, totalValue), "pool transfer failed");
        (bool ok, ) = payable(owner()).call{value: msg.value}("");
        require(ok, "fee forward failed");
    }

    /// @notice Public wallet checker: pending (sealed or not, not yet open)
    /// vs claimable (open now) totals for every Orb a wallet holds.
    function walletReport(address wallet) external view returns (
        uint256 orbCount,
        uint256 pendingCount,
        uint256 pendingValue,
        uint256 claimableCount,
        uint256 claimableValue,
        uint256 claimableFee
    ) {
        orbCount = nft.balanceOf(wallet);
        for (uint256 i = 0; i < orbCount; i++) {
            uint256 id = nft.tokenOfOwnerByIndex(wallet, i);
            if (claimed[id]) continue;
            uint256 w = nft.tokenWindow(id);
            uint256 fill = nft.windowMinted(w);
            if (isClaimable(id)) {
                claimableCount += 1;
                claimableValue += valueForFill(fill);
                claimableFee += feeForFill(fill);
            } else {
                pendingCount += 1;
                pendingValue += valueForFill(fill);
            }
        }
    }

    /// @notice Burn only the true excess above everything that can ever be
    /// owed. Owner only; callable any time the excess is positive.
    function burnExcess() external onlyOwner returns (uint256 burned) {
        uint256 futureReserve = MAX_PER_ORB * (MAX_SUPPLY - nft.totalMinted());
        uint256 reserve = totalUnclaimedLiability + futureReserve;
        uint256 bal = token.balanceOf(address(this));
        require(bal > reserve, "no excess");
        burned = bal - reserve;
        require(token.transfer(DEAD, burned), "burn failed");
        emit ExcessBurned(burned);
    }
}
