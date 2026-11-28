// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import "@openzeppelin/contracts/access/Ownable.sol";

/// @title AORBStaking — stake $AORB, earn $AORB. The Orb NFT is never staked.
/// Plans: 0 Flex 5% APR (exit anytime) · 1 Lock30 12% APR ·
/// 2 Lock90 25% APR. Minimum stake 10,000 $AORB. Leaving a lock early
/// returns the principal and forfeits all accrued rewards.
/// Rewards are paid from the Reserve & Staking pool (1,800,000,000
/// $AORB) that the owner funds into this contract, under a hard
/// emission cap of 600,000,000 $AORB per 365 days: if demand exceeds
/// the cap, rewards scale down pro-rata (only the remaining cap is paid).
contract AORBStaking is Ownable {
    uint256 public constant MIN_STAKE = 10_000 ether;
    uint256 public constant YEAR = 365 days;
    uint256 public constant EMISSION_CAP = 600_000_000 ether;
    uint256 public constant BPS = 10_000;

    IERC20 public immutable token;
    uint256 public totalPrincipal;
    mapping(uint256 => uint256) public rewardsPaidInYear; // yearIndex => paid

    struct Stake {
        uint256 amount;
        uint8 plan;
        uint256 start;
        uint256 unlock;
        bool active;
    }

    mapping(address => Stake[]) private _stakes;

    event Staked(address indexed user, uint256 indexed stakeIndex, uint256 amount, uint8 plan);
    event Unstaked(address indexed user, uint256 indexed stakeIndex, uint256 amount, uint256 reward, bool forfeited);

    constructor(address token_) Ownable(msg.sender) {
        token = IERC20(token_);
    }

    function aprBps(uint8 plan) public pure returns (uint256) {
        if (plan == 0) return 500;  // Flex 5%
        if (plan == 1) return 1200; // Lock30 12%
        if (plan == 2) return 2500; // Lock90 25%
        revert("bad plan");
    }

    function lockSeconds(uint8 plan) public pure returns (uint256) {
        if (plan == 0) return 0;
        if (plan == 1) return 30 days;
        if (plan == 2) return 90 days;
        revert("bad plan");
    }

    function stake(uint256 amount, uint8 plan) external {
        require(amount >= MIN_STAKE, "min stake 10,000");
        require(plan <= 2, "bad plan");
        require(token.transferFrom(msg.sender, address(this), amount), "transfer failed");
        _stakes[msg.sender].push(Stake({
            amount: amount,
            plan: plan,
            start: block.timestamp,
            unlock: block.timestamp + lockSeconds(plan),
            active: true
        }));
        totalPrincipal += amount;
        emit Staked(msg.sender, _stakes[msg.sender].length - 1, amount, plan);
    }

    function pendingReward(address user, uint256 index) public view returns (uint256) {
        Stake storage s = _stakes[user][index];
        if (!s.active) return 0;
        uint256 elapsed = block.timestamp - s.start;
        return (s.amount * aprBps(s.plan) * elapsed) / (BPS * YEAR);
    }

    function stakesCount(address user) external view returns (uint256) {
        return _stakes[user].length;
    }

    function getStake(address user, uint256 index) external view returns (Stake memory) {
        return _stakes[user][index];
    }

    function unstake(uint256 index) external {
        Stake storage s = _stakes[msg.sender][index];
        require(s.active, "stake closed");
        uint256 amount = s.amount;
        bool early = block.timestamp < s.unlock;
        uint256 reward = 0;
        if (!early) {
            // Compute BEFORE closing the stake: pendingReward() reads
            // s.active and would return 0 for a closed stake.
            reward = pendingReward(msg.sender, index);
            uint256 yearIndex = block.timestamp / YEAR;
            uint256 capLeft = EMISSION_CAP - rewardsPaidInYear[yearIndex];
            if (reward > capLeft) reward = capLeft;
            uint256 reserve = token.balanceOf(address(this)) - totalPrincipal;
            if (reward > reserve) reward = reserve;
            rewardsPaidInYear[yearIndex] += reward;
        }
        s.active = false;
        totalPrincipal -= amount;
        require(token.transfer(msg.sender, amount + reward), "payout failed");
        emit Unstaked(msg.sender, index, amount, reward, early);
    }
}
