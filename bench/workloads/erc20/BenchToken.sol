// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

/// A minimal standard ERC-20, written for the evm-rattle benchmarks.
///
/// Storage layout: slot 0 totalSupply, slot 1 balanceOf, slot 2 allowance.
/// The benchmark jobs put the runtime code in the pre-state and fill the
/// storage directly; no constructor runs.
contract BenchToken {
    string public constant name = "Bench Token";
    string public constant symbol = "BENCH";
    uint8 public constant decimals = 18;

    uint256 public totalSupply;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);

    function transfer(address to, uint256 amount) external returns (bool) {
        _transfer(msg.sender, to, amount);
        return true;
    }

    function approve(address spender, uint256 amount) external returns (bool) {
        allowance[msg.sender][spender] = amount;
        emit Approval(msg.sender, spender, amount);
        return true;
    }

    function transferFrom(address from, address to, uint256 amount) external returns (bool) {
        uint256 allowed = allowance[from][msg.sender];
        if (allowed != type(uint256).max) {
            require(allowed >= amount, "ERC20: insufficient allowance");
            unchecked {
                allowance[from][msg.sender] = allowed - amount;
            }
        }
        _transfer(from, to, amount);
        return true;
    }

    /// Benchmark entry point: `n` mints in one call. Mint number i (from 0)
    /// gives i + 1 units to address(0x1000 + i % 64), so the recipients are
    /// 64 rotating addresses. Returns the new total supply.
    /// Unrestricted on purpose: this token exists only inside benchmark jobs.
    function mintLoop(uint256 n) external returns (uint256) {
        for (uint256 i = 0; i < n; ++i) {
            _mint(address(uint160(0x1000 + (i % 64))), i + 1);
        }
        return totalSupply;
    }

    function _transfer(address from, address to, uint256 amount) internal {
        require(to != address(0), "ERC20: transfer to the zero address");
        uint256 fromBalance = balanceOf[from];
        require(fromBalance >= amount, "ERC20: transfer amount exceeds balance");
        unchecked {
            balanceOf[from] = fromBalance - amount;
        }
        balanceOf[to] += amount;
        emit Transfer(from, to, amount);
    }

    function _mint(address to, uint256 amount) internal {
        totalSupply += amount;
        balanceOf[to] += amount;
        emit Transfer(address(0), to, amount);
    }
}
