// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import "@openzeppelin/contracts/access/Ownable.sol";

/// @title AORBPrizes — automatic prize delivery for AgentOrb programs
/// whose winners are decided off-chain: the weekly Leaderboard, Quiz,
/// Mini games, X promotion, and the launch Airdrop.
///
/// The owner never sends tokens by hand. For each program round the
/// owner only PUBLISHES the winner list on-chain — createRound(label),
/// addWinners(...) in as many batches as needed (an airdrop list can
/// hold thousands of wallets), then openRound(...) which starts the
/// claim clock. Every winner then claims their own prize with claim():
/// the exact published amount lands in their wallet in that same
/// transaction, exactly once. After the claim deadline the owner calls
/// sweepRound(...) and every unclaimed prize returns to the owner
/// wallet for reuse. Funded once from the program pools (Leaderboard
/// 1.5B + Quiz & mini games 1.2B + X promotion 0.9B + Community &
/// airdrop 2.4B = 6,000,000,000 $AORB).
contract AORBPrizes is Ownable {
    IERC20 public immutable token;

    struct Round {
        string label;
        uint256 deadline; // 0 while the round is not open yet
        uint256 totalAllocated;
        uint256 totalClaimed;
        bool swept;
    }

    Round[] public rounds;
    // roundId => wallet => prize amount (0 = not a winner)
    mapping(uint256 => mapping(address => uint256)) public prizeOf;
    // roundId => wallet => already claimed
    mapping(uint256 => mapping(address => bool)) public claimed;

    event RoundCreated(uint256 indexed roundId, string label);
    event WinnersAdded(uint256 indexed roundId, uint256 count, uint256 amountAdded);
    event RoundOpened(uint256 indexed roundId, uint256 deadline);
    event PrizeClaimed(uint256 indexed roundId, address indexed wallet, uint256 amount);
    event RoundSwept(uint256 indexed roundId, uint256 returnedAmount);

    constructor(address token_) Ownable(msg.sender) {
        token = IERC20(token_);
    }

    function roundsCount() public view returns (uint256) {
        return rounds.length;
    }

    /// @notice Create a round in DRAFT state (no claims possible yet).
    function createRound(string calldata label) external onlyOwner returns (uint256 roundId) {
        roundId = rounds.length;
        rounds.push(Round({label: label, deadline: 0, totalAllocated: 0, totalClaimed: 0, swept: false}));
        emit RoundCreated(roundId, label);
    }

    /// @notice Add a batch of winners to a DRAFT round. One entry per
    /// wallet per round; amounts must be positive.
    function addWinners(uint256 roundId, address[] calldata wallets, uint256[] calldata amounts) external onlyOwner {
        require(roundId < rounds.length, "no such round");
        require(rounds[roundId].deadline == 0, "round already open");
        require(wallets.length == amounts.length, "length mismatch");
        uint256 added = 0;
        for (uint256 i = 0; i < wallets.length; i++) {
            require(wallets[i] != address(0), "zero wallet");
            require(amounts[i] > 0, "zero amount");
            require(prizeOf[roundId][wallets[i]] == 0, "duplicate winner");
            prizeOf[roundId][wallets[i]] = amounts[i];
            added += amounts[i];
        }
        rounds[roundId].totalAllocated += added;
        emit WinnersAdded(roundId, wallets.length, added);
    }

    /// @notice Open a round: claims run until now + claimWindowSeconds.
    function openRound(uint256 roundId, uint256 claimWindowSeconds) external onlyOwner {
        require(roundId < rounds.length, "no such round");
        require(rounds[roundId].deadline == 0, "round already open");
        require(rounds[roundId].totalAllocated > 0, "no winners yet");
        require(token.balanceOf(address(this)) >= rounds[roundId].totalAllocated, "pool short for this round");
        rounds[roundId].deadline = block.timestamp + claimWindowSeconds;
        emit RoundOpened(roundId, rounds[roundId].deadline);
    }

    /// @notice Claim your prize from an open round. Exact published
    /// amount, once per wallet per round, before the deadline.
    function claim(uint256 roundId) external {
        require(roundId < rounds.length, "no such round");
        Round storage r = rounds[roundId];
        require(r.deadline != 0, "round not open");
        require(block.timestamp <= r.deadline, "claim window closed");
        uint256 amount = prizeOf[roundId][msg.sender];
        require(amount > 0, "not a winner");
        require(!claimed[roundId][msg.sender], "already claimed");
        claimed[roundId][msg.sender] = true;
        r.totalClaimed += amount;
        require(token.transfer(msg.sender, amount), "transfer failed");
        emit PrizeClaimed(roundId, msg.sender, amount);
    }

    /// @notice After the deadline: return every unclaimed prize of the
    /// round to the owner wallet for reuse in later rounds.
    function sweepRound(uint256 roundId) external onlyOwner returns (uint256 returned) {
        require(roundId < rounds.length, "no such round");
        Round storage r = rounds[roundId];
        require(r.deadline != 0, "round not open");
        require(block.timestamp > r.deadline, "claim window still open");
        require(!r.swept, "already swept");
        r.swept = true;
        returned = r.totalAllocated - r.totalClaimed;
        if (returned > 0) {
            require(token.transfer(owner(), returned), "transfer failed");
        }
        emit RoundSwept(roundId, returned);
    }
}
