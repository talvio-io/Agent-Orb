// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

/// @title OrbStake — stake Scan Orbs, earn $AORB every day.
/// @notice The second act for an Orb after its $AORB claim: a sealed Orb
/// keeps earning daily rewards weighted by its claim tier
/// (NFT.tierOf: 1 = 10,000 · 2 = 30,000 · 3 = 60,000 · 4 = 110,000 window).
/// Rewards are paid from the $AORB balance the owner funds into this
/// contract. Accrual never creates debt beyond the funded balance:
/// claim() pays what is accrued or what the pool holds, whichever is
/// smaller, and the unpaid remainder stays banked. Unstake any time;
/// rewards accrued up to the unstake are banked, never forfeited.
/// Self-contained: no imports, no proxies, no upgrade path.

interface IOrbNFT {
    function ownerOf(uint256 tokenId) external view returns (address);
    function transferFrom(address from, address to, uint256 tokenId) external;
    function tierOf(uint256 tokenId) external view returns (uint256);
    function isSealed(uint256 tokenId) external view returns (bool);
}

interface IAORB {
    function balanceOf(address account) external view returns (uint256);
    function transfer(address to, uint256 amount) external returns (bool);
}

contract OrbStake {
    uint256 public constant DAY = 1 days;
    uint256 public constant MAX_BATCH = 50;

    IOrbNFT public immutable nft;
    IAORB public immutable token;

    address public owner;

    /// @notice Daily reward per staked Orb, in $AORB wei, by tier 1..4
    /// (index 0 unused). Owner-tunable; accrual is computed lazily at
    /// the current rate, so a rate change also re-prices accrual that
    /// has not been settled yet — settle (claim/unstake) before a
    /// change takes effect if that matters.
    uint256[5] public ratePerDay;

    struct StakeInfo {
        address owner;
        uint8 tier;
        uint64 lastAccrual;
    }

    mapping(uint256 => StakeInfo) public stakes; // tokenId => stake
    mapping(address => uint256[]) public stakedOf; // user => tokenIds
    mapping(address => uint256) public banked; // settled, unclaimed rewards

    uint256 public totalStaked;
    uint256 public totalRewardsPaid;

    bool private _locked;

    event Staked(address indexed user, uint256 indexed tokenId, uint8 tier);
    event Unstaked(address indexed user, uint256 indexed tokenId);
    event Claimed(address indexed user, uint256 amount);
    event RateSet(uint8 indexed tier, uint256 ratePerDay);
    event OwnerSet(address indexed newOwner);
    event Withdrawn(address indexed to, uint256 amount);

    modifier onlyOwner() {
        require(msg.sender == owner, "not owner");
        _;
    }

    modifier nonReentrant() {
        require(!_locked, "reentrant");
        _locked = true;
        _;
        _locked = false;
    }

    constructor(address nft_, address token_) {
        require(nft_ != address(0) && token_ != address(0), "zero address");
        nft = IOrbNFT(nft_);
        token = IAORB(token_);
        owner = msg.sender;
        // Defaults: an Orb re-earns its full claim value in 250 days.
        ratePerDay[1] = 400 ether; // tier 1 · claim 10,000
        ratePerDay[2] = 1200 ether; // tier 2 · claim 30,000
        ratePerDay[3] = 2400 ether; // tier 3 · claim 60,000
        ratePerDay[4] = 4400 ether; // tier 4 · claim 110,000
    }

    // ------------------------------------------------------------- staking

    /// @notice Stake sealed Orbs. Approve this contract on the NFT first
    /// (setApprovalForAll). Tier is snapshotted at stake time; a sealed
    /// Orb's tier can never change afterwards.
    function stake(uint256[] calldata tokenIds) external nonReentrant {
        require(tokenIds.length > 0 && tokenIds.length <= MAX_BATCH, "bad batch");
        for (uint256 i = 0; i < tokenIds.length; i++) {
            uint256 id = tokenIds[i];
            require(stakes[id].owner == address(0), "already staked");
            require(nft.ownerOf(id) == msg.sender, "not your orb");
            uint256 tier = nft.tierOf(id);
            require(tier >= 1 && tier <= 4, "orb not sealed yet");
            nft.transferFrom(msg.sender, address(this), id);
            stakes[id] = StakeInfo({
                owner: msg.sender,
                tier: uint8(tier),
                lastAccrual: uint64(block.timestamp)
            });
            stakedOf[msg.sender].push(id);
            totalStaked++;
            emit Staked(msg.sender, id, uint8(tier));
        }
    }

    /// @notice Unstake Orbs. Rewards accrued so far are banked to your
    /// balance (claim them any time) — nothing is forfeited.
    function unstake(uint256[] calldata tokenIds) external nonReentrant {
        require(tokenIds.length > 0 && tokenIds.length <= MAX_BATCH, "bad batch");
        for (uint256 i = 0; i < tokenIds.length; i++) {
            uint256 id = tokenIds[i];
            StakeInfo memory s = stakes[id];
            require(s.owner == msg.sender, "not your stake");
            banked[msg.sender] += _pendingOf(s);
            _removeFromList(msg.sender, id);
            delete stakes[id];
            totalStaked--;
            nft.transferFrom(address(this), msg.sender, id);
            emit Unstaked(msg.sender, id);
        }
    }

    // ------------------------------------------------------------- rewards

    function _pendingOf(StakeInfo memory s) internal view returns (uint256) {
        uint256 rate = ratePerDay[s.tier];
        if (rate == 0) return 0;
        return (rate * (block.timestamp - s.lastAccrual)) / DAY;
    }

    /// @notice Pending (unsettled) rewards of one staked Orb.
    function pendingOfToken(uint256 tokenId) public view returns (uint256) {
        StakeInfo memory s = stakes[tokenId];
        if (s.owner == address(0)) return 0;
        return _pendingOf(s);
    }

    /// @notice Everything a wallet can claim right now: banked rewards
    /// plus the live accrual of all its staked Orbs.
    function pendingOf(address user) public view returns (uint256 total) {
        total = banked[user];
        uint256[] memory ids = stakedOf[user];
        for (uint256 i = 0; i < ids.length; i++) {
            total += _pendingOf(stakes[ids[i]]);
        }
    }

    /// @notice Settle all accrual into the banked balance, then pay out
    /// min(banked, pool balance). Any unpaid remainder stays banked.
    function claim() external nonReentrant returns (uint256 paid) {
        uint256[] memory ids = stakedOf[msg.sender];
        for (uint256 i = 0; i < ids.length; i++) {
            StakeInfo storage s = stakes[ids[i]];
            banked[msg.sender] += _pendingOf(s);
            s.lastAccrual = uint64(block.timestamp);
        }
        uint256 amt = banked[msg.sender];
        require(amt > 0, "nothing to claim");
        uint256 bal = token.balanceOf(address(this));
        paid = amt < bal ? amt : bal;
        require(paid > 0, "reward pool empty");
        banked[msg.sender] = amt - paid;
        totalRewardsPaid += paid;
        require(token.transfer(msg.sender, paid), "transfer failed");
        emit Claimed(msg.sender, paid);
    }

    // ------------------------------------------------------------- views

    function stakedCount(address user) external view returns (uint256) {
        return stakedOf[user].length;
    }

    function poolBalance() external view returns (uint256) {
        return token.balanceOf(address(this));
    }

    // ------------------------------------------------------------- owner

    function setRate(uint8 tier, uint256 rate) external onlyOwner {
        require(tier >= 1 && tier <= 4, "bad tier");
        ratePerDay[tier] = rate;
        emit RateSet(tier, rate);
    }

    /// @notice Owner reclaims $AORB from the reward pool.
    function withdraw(uint256 amount) external onlyOwner nonReentrant {
        require(token.transfer(msg.sender, amount), "transfer failed");
        emit Withdrawn(msg.sender, amount);
    }

    function setOwner(address newOwner) external onlyOwner {
        require(newOwner != address(0), "zero address");
        owner = newOwner;
        emit OwnerSet(newOwner);
    }

    // ------------------------------------------------------------- internals

    function _removeFromList(address user, uint256 tokenId) internal {
        uint256[] storage list = stakedOf[user];
        for (uint256 i = 0; i < list.length; i++) {
            if (list[i] == tokenId) {
                list[i] = list[list.length - 1];
                list.pop();
                return;
            }
        }
        revert("not in list");
    }

    /// @notice Accept plain safe transfers so an Orb sent here by mistake
    /// is visible; it is NOT staked (no rewards) — owner of the token can
    /// be recovered only by a future contract action, so prefer stake().
    function onERC721Received(
        address,
        address,
        uint256,
        bytes calldata
    ) external pure returns (bytes4) {
        return this.onERC721Received.selector;
    }
}
