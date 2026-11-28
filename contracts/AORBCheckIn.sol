// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import "@openzeppelin/contracts/access/Ownable.sol";

/// @title AORBCheckIn — the AgentOrb daily check-in.
/// Funded ONCE from the Daily check-in pool (5% = 1,500,000,000 $AORB).
/// Any wallet calls checkIn() once per UTC day and this contract pays
/// DAILY_REWARD $AORB instantly, in the same transaction. No owner
/// action, no manual sending, ever. One check-in per wallet per day is
/// enforced on-chain by the day counter. If the pool runs dry the call
/// reverts — a check-in can never pay partially or pay twice.
contract AORBCheckIn is Ownable {
    uint256 public constant DAILY_REWARD = 250 ether; // $AORB units
    uint256 public constant DAY_SECONDS = 86_400;

    IERC20 public immutable token;
    mapping(address => uint256) public lastCheckInDay; // wallet => UTC day number
    uint256 public totalPaid;
    uint256 public totalCheckIns;

    event CheckedIn(address indexed wallet, uint256 indexed day, uint256 amount);

    constructor(address token_) Ownable(msg.sender) {
        token = IERC20(token_);
    }

    function currentDay() public view returns (uint256) {
        return block.timestamp / DAY_SECONDS;
    }

    function canCheckIn(address wallet) public view returns (bool) {
        return lastCheckInDay[wallet] < currentDay()
            && token.balanceOf(address(this)) >= DAILY_REWARD;
    }

    /// @notice Claim today's 250 $AORB. One per wallet per UTC day.
    function checkIn() external {
        uint256 day = currentDay();
        require(lastCheckInDay[msg.sender] < day, "already checked in today");
        require(token.balanceOf(address(this)) >= DAILY_REWARD, "pool empty");
        lastCheckInDay[msg.sender] = day;
        totalPaid += DAILY_REWARD;
        totalCheckIns += 1;
        require(token.transfer(msg.sender, DAILY_REWARD), "transfer failed");
        emit CheckedIn(msg.sender, day, DAILY_REWARD);
    }
}
