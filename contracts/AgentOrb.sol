// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import "@openzeppelin/contracts/token/ERC721/extensions/ERC721Enumerable.sol";
import "@openzeppelin/contracts/access/Ownable.sol";
import "@openzeppelin/contracts/token/ERC20/IERC20.sol";

interface IAgentIdRegistry {
    function balanceOf(address owner) external view returns (uint256);
}

interface IClaimSync {
    function onSeal(uint256 windowId, uint256 fill) external;
}

/// @title AgentOrb — the Scan Orb NFT on BNB Chain.
/// 100,000 Orbs, minted in hourly windows (24/day, on the hour UTC).
/// Every window holds exactly 110 slots: #1-100 FREE for Binance Agent ID
/// holders (max 1 free per wallet per window), then a paid ladder open to
/// any wallet — #101-102 at 0.0004 BNB, #103-106 at 0.0006 BNB,
/// #107-110 at 0.0008 BNB (max 10 paid per wallet per window).
/// Unfilled slots expire at window close; they never roll over and never
/// consume supply. When a window closes it can be sealed: its fill sets
/// the claim value of every Orb inside it (see OrbClaim).
/// All paid BNB is forwarded straight to the owner wallet — this
/// contract never holds a BNB balance.
contract AgentOrb is ERC721Enumerable, Ownable {
    uint256 public constant MAX_SUPPLY = 100_000;
    uint256 public constant WINDOW_SECONDS = 3600;
    uint256 public constant WINDOW_CAP = 110;
    uint256 public constant FREE_CAP = 100;
    uint256 public constant MAX_FREE_PER_WALLET = 1;
    uint256 public constant MAX_PAID_PER_WALLET = 10;
    uint256 public constant PRICE_TIER_1 = 0.0004 ether; // slots 101-102
    uint256 public constant PRICE_TIER_2 = 0.0006 ether; // slots 103-106
    uint256 public constant PRICE_TIER_3 = 0.0008 ether; // slots 107-110

    /// @notice The Binance Agent ID registry (mainnet:
    /// 0x60B9262456dE011F7d15a54CdD8c48bAaa8B022F). Immutable, set at deploy.
    IAgentIdRegistry public immutable agentId;

    bool public mintOpen;
    uint256 public totalMinted;
    address public claimContract;
    string private _baseTokenURI;

    mapping(uint256 => uint256) public windowMinted; // windowId => mints in window
    mapping(uint256 => uint256) public windowPaid; // windowId => paid mints in window
    mapping(uint256 => bool) public windowSealed;
    mapping(uint256 => uint256) public tokenWindow; // tokenId => windowId
    mapping(uint256 => mapping(address => uint256)) public freeMintedIn;
    mapping(uint256 => mapping(address => uint256)) public paidMintedIn;
    mapping(address => uint256) public mintedBy; // wallet => lifetime mints

    // Referral binding. An invitee binds their inviter ONCE, and only
    // before their own first mint (no retroactive binding). First bind
    // wins and can never change; self-referral is impossible. Rewards
    // are paid automatically at the invitee's first mint (see below).
    mapping(address => address) public referrerOf; // invitee => inviter
    mapping(address => uint256) public referralCount; // inviter => bound invitees

    // Automatic referral payout. The owner wires the $AORB token once
    // (setAorbToken) and funds this contract ONCE with the full lifetime
    // referral liability: 100,000 possible invitees x 3,500 = 350,000,000
    // $AORB (a plain transfer in at deploy; no top-ups ever needed). At a bound invitee's
    // FIRST mint, this contract pays REFERRAL_INVITER to the inviter and
    // REFERRAL_INVITEE to the invitee inside the same transaction, once
    // per invitee, ever. If the token is unwired or the stock is short,
    // the mint still succeeds and the referral stays unpaid (referralPaid
    // false) — the owner can settle it manually from the ReferralBound +
    // mint events. A referral can never block a mint.
    uint256 public constant REFERRAL_INVITER = 2_500 ether; // $AORB units
    uint256 public constant REFERRAL_INVITEE = 1_000 ether;
    IERC20 public aorbToken;
    mapping(address => bool) public referralPaid; // invitee => settled

    event MintOpenSet(bool open);
    event ReferralBound(address indexed inviter, address indexed invitee);
    event ReferralPaid(address indexed inviter, address indexed invitee);
    event FreeMinted(address indexed minter, uint256 indexed tokenId, uint256 indexed windowId);
    event PaidMinted(address indexed minter, uint256 indexed tokenId, uint256 indexed windowId, uint256 priceWei);
    event WindowSealed(uint256 indexed windowId, uint256 fill);

    constructor(address agentId_) ERC721("Scan Orb", "ORB") Ownable(msg.sender) {
        agentId = IAgentIdRegistry(agentId_);
    }

    function currentWindow() public view returns (uint256) {
        return block.timestamp / WINDOW_SECONDS;
    }

    function windowEnd(uint256 windowId) public pure returns (uint256) {
        return (windowId + 1) * WINDOW_SECONDS;
    }

    /// @notice Price in wei of the n-th PAID mint inside a window (1..10):
    /// paid #1-2 = window slots 101-102, #3-6 = 103-106, #7-10 = 107-110.
    /// The ladder follows the paid count, so it is identical no matter how
    /// the free and paid mints interleave inside the window.
    function slotPrice(uint256 paidIndex) public pure returns (uint256) {
        if (paidIndex <= 2) return PRICE_TIER_1;
        if (paidIndex <= 6) return PRICE_TIER_2;
        return PRICE_TIER_3;
    }

    /// @notice Total wei a paid mint of `count` Orbs costs right now.
    function paidQuote(uint256 count) public view returns (uint256 total) {
        uint256 paid = windowPaid[currentWindow()];
        for (uint256 i = 0; i < count; i++) {
            total += slotPrice(paid + 1 + i);
        }
    }

    /// @notice Wire the claim contract once, right after it deploys.
    function setClaimContract(address claim_) external onlyOwner {
        require(claimContract == address(0), "already set");
        claimContract = claim_;
    }

    function setMintOpen(bool open) external onlyOwner {
        mintOpen = open;
        emit MintOpenSet(open);
    }

    function setBaseURI(string calldata uri) external onlyOwner {
        _baseTokenURI = uri;
    }

    /// @notice Wire the $AORB token for referral payouts. Once only.
    function setAorbToken(address token_) external onlyOwner {
        require(address(aorbToken) == address(0), "already set");
        aorbToken = IERC20(token_);
    }

    /// @notice Pay a first-mint referral if possible; never reverts.
    function _payReferral(address invitee) internal {
        address inviter = referrerOf[invitee];
        if (inviter == address(0) || referralPaid[invitee]) return;
        if (address(aorbToken) == address(0)) return;
        uint256 total = REFERRAL_INVITER + REFERRAL_INVITEE;
        if (aorbToken.balanceOf(address(this)) < total) return;
        referralPaid[invitee] = true;
        aorbToken.transfer(inviter, REFERRAL_INVITER);
        aorbToken.transfer(invitee, REFERRAL_INVITEE);
        emit ReferralPaid(inviter, invitee);
    }

    /// @notice Bind your inviter. One-time, pre-first-mint, irreversible.
    function bindReferrer(address inviter) external {
        require(inviter != address(0), "zero inviter");
        require(inviter != msg.sender, "self referral");
        require(referrerOf[msg.sender] == address(0), "already bound");
        require(mintedBy[msg.sender] == 0, "already minted");
        referrerOf[msg.sender] = inviter;
        referralCount[inviter] += 1;
        emit ReferralBound(inviter, msg.sender);
    }

    function freeMint(uint256 count) external {
        require(mintOpen, "mint closed");
        require(count == MAX_FREE_PER_WALLET, "free mint is 1 per window");
        require(agentId.balanceOf(msg.sender) > 0, "Agent ID required");
        uint256 w = currentWindow();
        require(windowMinted[w] - windowPaid[w] < FREE_CAP, "free slots full");
        require(freeMintedIn[w][msg.sender] == 0, "free already used");
        require(totalMinted < MAX_SUPPLY, "sold out");
        freeMintedIn[w][msg.sender] = 1;
        windowMinted[w] += 1;
        mintedBy[msg.sender] += 1;
        totalMinted += 1;
        tokenWindow[totalMinted] = w;
        _safeMint(msg.sender, totalMinted);
        emit FreeMinted(msg.sender, totalMinted, w);
        _payReferral(msg.sender);
    }

    function paidMint(uint256 count) external payable {
        require(mintOpen, "mint closed");
        require(count >= 1 && count <= MAX_PAID_PER_WALLET, "count 1-10");
        uint256 w = currentWindow();
        require(paidMintedIn[w][msg.sender] + count <= MAX_PAID_PER_WALLET, "paid cap per window");
        require(windowMinted[w] + count <= WINDOW_CAP, "window full");
        require(totalMinted + count <= MAX_SUPPLY, "sold out");
        uint256 paid = windowPaid[w];
        uint256 cost = 0;
        for (uint256 i = 0; i < count; i++) {
            cost += slotPrice(paid + 1 + i);
        }
        require(msg.value == cost, "exact price required");
        paidMintedIn[w][msg.sender] += count;
        windowMinted[w] += count;
        windowPaid[w] += count;
        mintedBy[msg.sender] += count;
        for (uint256 i = 0; i < count; i++) {
            totalMinted += 1;
            tokenWindow[totalMinted] = w;
            _safeMint(msg.sender, totalMinted);
            emit PaidMinted(msg.sender, totalMinted, w, slotPrice(paid + 1 + i));
        }
        (bool ok, ) = payable(owner()).call{value: msg.value}("");
        require(ok, "forward failed");
        _payReferral(msg.sender);
    }

    /// @notice Seal a closed window: locks its fill forever. Anyone may call.
    function sealWindow(uint256 windowId) external {
        require(block.timestamp >= windowEnd(windowId), "window still open");
        require(!windowSealed[windowId], "already sealed");
        windowSealed[windowId] = true;
        emit WindowSealed(windowId, windowMinted[windowId]);
        if (claimContract != address(0)) {
            IClaimSync(claimContract).onSeal(windowId, windowMinted[windowId]);
        }
    }

    function isSealed(uint256 tokenId) public view returns (bool) {
        return windowSealed[tokenWindow[tokenId]];
    }

    /// @notice Claim tier of a token: 0 = unsealed, 1..4 by its window's fill.
    function tierOf(uint256 tokenId) public view returns (uint256) {
        uint256 w = tokenWindow[tokenId];
        if (!windowSealed[w]) return 0;
        uint256 fill = windowMinted[w];
        if (fill <= 103) return 1;
        if (fill <= 107) return 2;
        if (fill <= 109) return 3;
        return 4;
    }

    function tokenURI(uint256 tokenId) public view override returns (string memory) {
        _requireOwned(tokenId);
        uint256 tier = tierOf(tokenId);
        if (tier == 0) tier = 1; // unsealed Orbs show Tier I until their window seals
        return string(abi.encodePacked(_baseTokenURI, "tier", _toString(tier), ".json"));
    }

    function _toString(uint256 v) internal pure returns (string memory) {
        if (v == 0) return "0";
        uint256 len;
        uint256 n = v;
        while (n > 0) { len++; n /= 10; }
        bytes memory b = new bytes(len);
        while (v > 0) { b[--len] = bytes1(uint8(48 + (v % 10))); v /= 10; }
        return string(b);
    }
}
