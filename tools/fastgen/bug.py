#!/usr/bin/env python3
"""bug.py N GOOD OUT : writes the fast loop with planted bug N."""
import sys, re
n, good, out = int(sys.argv[1]), sys.argv[2], sys.argv[3]
t = open(good).read()
def arm(op):
    a = t.index(f"            {op} => {{\n")
    b = t.index("\n            }\n", a) + len("\n            }\n")
    return a, b
def in_arm(op, old, new, count=1):
    global t
    a, b = arm(op)
    body = t[a:b]
    assert body.count(old) >= 1, (op, old, body)
    body = body.replace(old, new, count)
    t = t[:a] + body + t[b:]
if n == 1:    # ADD charging 2
    in_arm('0x01', 'gas -= VERY_LOW;', 'gas -= BASE;')
elif n == 2:  # SUB with its operands swapped
    in_arm('0x03', 'x.sub(y)', 'y.sub(x)')
elif n == 3:  # LT computing GT
    in_arm('0x10', 'x.lt(y)', 'y.lt(x)')
elif n == 4:  # DUP1 copying the item one deeper
    in_arm('0x80', '0 < len', '1 < len')
    in_arm('0x80', 'len - 1 - 0', 'len - 1 - 1')
elif n == 5:  # SWAP1 swapping with the item one deeper
    in_arm('0x90', '1 < len', '2 < len')
    in_arm('0x90', 'swap_items(&mut frame.stack, len, 1)', 'swap_items(&mut frame.stack, len, 2)')
elif n == 6:  # PUSH2 advancing the counter by 2
    in_arm('0x61', 'pc = end;', 'pc = end - 1;')
elif n == 7:  # JUMP not checking the destination
    in_arm('0x56', 'if frame.is_jump_destination(target) {', 'if frame.is_jump_destination(target) || true {')
elif n == 8:  # JUMPI jumping when the condition is zero
    in_arm('0x57', 'if test.is_zero() {', 'if !test.is_zero() {')
elif n == 9:  # MSTORE writing at offset + 1
    in_arm('0x52', 'holds_word(&frame.memory, start)', 'holds_word(&frame.memory, start + 1)')
    in_arm('0x52', 'write_word(&mut frame.memory, start, value)', 'write_word(&mut frame.memory, start + 1, value)')
elif n == 10:  # MLOAD not checking that the memory covers the range
    in_arm('0x51', 'if frame.size_with(size, start, 32) == size {', 'if frame.size_with(size, start, 32) >= size {')
elif n == 11:  # room for 1025 items
    in_arm('0x60', 'len < LIMIT', 'len <= LIMIT')
elif n == 12:  # the locals not written back before the plain path
    old = "        frame.pc = pc;\n        frame.gas_left = gas;\n        if ops::asks_host(op) {"
    assert t.count(old) == 1
    t = t.replace(old, "        if ops::asks_host(op) {")
elif n == 13:  # an arm for SLOAD, which asks the host
    a, _ = arm('0x56')
    t = t[:a] + '''            0x54 => {
                let len = frame.stack.len();
                if gas >= 100 && len >= 1 && len <= LIMIT {
                    put_1(&mut frame.stack, len, U256::ZERO);
                    gas -= 100;
                    pc += 1;
                    continue;
                }
            }
''' + t[a:]
elif n == 14:  # DUP1 copying the item one deeper, under the same test
    in_arm('0x80', 'len - 1 - 0', 'len - 1 - 1')
elif n == 15:  # SWAP1 swapping with the item one deeper, under the same test
    in_arm('0x90', 'swap_items(&mut frame.stack, len, 1)', 'swap_items(&mut frame.stack, len, 2)')
else:
    raise Exception(n)
open(out, 'w').write(t)
