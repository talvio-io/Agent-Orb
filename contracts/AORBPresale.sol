// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import "@openzeppelin/contracts/access/Ownable.sol";

/// @title AORBPresale — the AgentOrb presale.
/// Fixed rate: 1 BNB = 200,000,000 $AORB. Min buy 0.005 BNB
/// (= 1,000,000 $AORB), max 1 BNB per wallet. The contract is funded
/// with the 3,000,000,000 $AORB presale allocation; a sellout raises
/// exactly 15 BNB, which the owner pairs into liquidity at listing.
/// BNB is forwarded straight to the owner wallet. After the owner ends
/// the presale, unsold tokens are burned (burn path 1).
contract AORBPresale is Ownable {
    uint256 public constant TOKENS_PER_WEI = 200_000_000; // 1 BNB (1e18 wei) -> 200,000,000 $AORB (200M * 1e18 units)
    uint256 public constant MIN_BUY = 0.005 ether;
    uint256 public constant MAX_PER_WALLET = 1 ether;
    address public constant DEAD = 0x000000000000000000000000000000000000dEaD;

    IERC20 public immutable token;
    bool public presaleOpen;
    uint256 public totalRaised;
    mapping(address => uint256) public bought;

    event PresaleOpenSet(bool open);
    event Bought(address indexed buyer, uint256 bnbWei, uint256 tokenAmount);
    event UnsoldBurned(uint256 amount);

    constructor(address token_) Ownable(msg.sender) {
        token = IERC20(token_);
    }

    function setPresaleOpen(bool open) external onlyOwner {
        presaleOpen = open;
        emit PresaleOpenSet(open);
    }

    function buy() external payable {
        require(presaleOpen, "presale closed");
        require(msg.value >= MIN_BUY, "below min buy");
        require(bought[msg.sender] + msg.value <= MAX_PER_WALLET, "wallet cap 1 BNB");
        uint256 amount = msg.value * TOKENS_PER_WEI;
        require(token.balanceOf(address(this)) >= amount, "sold out");
        bought[msg.sender] += msg.value;
        totalRaised += msg.value;
        require(token.transfer(msg.sender, amount), "token transfer failed");
        (bool ok, ) = payable(owner()).call{value: msg.value}("");
        require(ok, "forward failed");
        emit Bought(msg.sender, msg.value, amount);
    }

    /// @notice After the presale ends: burn every unsold token.
    function burnUnsold() external onlyOwner returns (uint256 burned) {
        require(!presaleOpen, "close presale first");
        burned = token.balanceOf(address(this));
        require(burned > 0, "nothing to burn");
        require(token.transfer(DEAD, burned), "burn failed");
        emit UnsoldBurned(burned);
    }
}
