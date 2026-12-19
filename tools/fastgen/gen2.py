#!/usr/bin/env python3
"""Writes interp/fast/src/local.rt (the fast loop with its contract) and arms.json (what each `continue` is).
Usage: gen2.py OUT ARMS.json [stage]"""
import sys, json
out = sys.argv[1]
armsout = sys.argv[2]
stage = int(sys.argv[3]) if len(sys.argv) > 3 else 9

import os
HERE = os.path.dirname(os.path.abspath(__file__))
HEAD = open(os.path.join(HERE, 'head.rt')).read()
TAIL = open(os.path.join(HERE, 'tail.rt')).read()

arms = []   # (text, [descriptor for each continue in order])
def arm(pattern, name, body, descs):
    lines = body.strip('\n').split('\n')
    text = ''
    if name:
        text += f'            // {name}\n'
    text += f'            {pattern} => {{\n'
    for l in lines:
        text += '                ' + l + '\n' if l else '\n'
    text += '            }\n'
    arms.append((text, descs))

U = ['of_word', 'word', 'M', 'div_value', 'sdiv_value', 'mod_value', 'smod_value', 'addmod_value', 'mulmod_value',
     'signextend_value', 'slt_value', 'not_value', 'byte_value', 'shl_value', 'shr_value', 'sar_value', 'clz_value']
def rt(spec):
    """The AnTT text of a value as a clause of local.rt writes it."""
    import re
    return re.sub(r'\b(' + '|'.join(U) + r')\b', lambda m: 'u256specs.' + m.group(1), spec)

COST = {'BASE': 2, 'VERY_LOW': 3, 'LOW': 5, 'MID': 8, 'HIGH': 10, 'JUMPDEST': 1}

def binary(code, name, cost, expr, spec):
    arm(code, name, f'''let len = frame.stack.len();
if gas >= {cost} && len >= 2 && len <= LIMIT + 1 {{
    let x = item(&frame.stack, len - 1);
    let y = item(&frame.stack, len - 2);
    let value = {expr};
    prove! {{ value ≡ {rt(spec)} }};
    put_2(&mut frame.stack, len, value);
    gas -= {cost};
    pc += 1;
    continue;
}}''', [dict(kind='binary', op=int(code, 16), cost=COST[cost], fn='(λ x y. ' + spec + ')')])

def unary(code, name, cost, expr, spec):
    arm(code, name, f'''let len = frame.stack.len();
if gas >= {cost} && len >= 1 && len <= LIMIT {{
    let x = item(&frame.stack, len - 1);
    let value = {expr};
    prove! {{ value ≡ {rt(spec)} }};
    put_1(&mut frame.stack, len, value);
    gas -= {cost};
    pc += 1;
    continue;
}}''', [dict(kind='unary', op=int(code, 16), cost=COST[cost], fn='(λ x. ' + spec + ')')])

def ternary(code, name, cost, expr, spec):
    arm(code, name, f'''let len = frame.stack.len();
if gas >= {cost} && len >= 3 && len <= LIMIT + 2 {{
    let x = item(&frame.stack, len - 1);
    let y = item(&frame.stack, len - 2);
    let n = item(&frame.stack, len - 3);
    let value = {expr};
    prove! {{ value ≡ {rt(spec)} }};
    put_3(&mut frame.stack, len, value);
    gas -= {cost};
    pc += 1;
    continue;
}}''', [dict(kind='ternary', op=int(code, 16), cost=COST[cost], fn='(λ x y n. ' + spec + ')')])

def fresh(code, name, expr, clause, value):
    """An instruction that pushes a value that needs no operand. `clause` is the value as local.rt's
    clause writes it, `value` as the answer writes it (over `known`)."""
    arm(code, name, f'''let len = frame.stack.len();
if gas >= BASE && len < LIMIT {{
    let value = {expr};
    prove! {{ value ≡ {clause} }};
    frame.stack.push(value);
    gas -= BASE;
    pc += 1;
    continue;
}}''', [dict(kind='fresh', op=int(code, 16), value=value)])

binary('0x01', 'ADD', 'VERY_LOW', 'x.add(y)', 'of_word ((word x + word y) % M)')
binary('0x02', 'MUL', 'LOW', 'x.mul(y)', 'of_word ((word x * word y) % M)')
binary('0x03', 'SUB', 'VERY_LOW', 'x.sub(y)', 'of_word ((word x + M - word y) % M)')
binary('0x04', 'DIV', 'LOW', 'x.div(y)', 'of_word (div_value (word x) (word y))')
binary('0x05', 'SDIV', 'LOW', 'x.sdiv(y)', 'of_word (sdiv_value (word x) (word y))')
binary('0x06', 'MOD', 'LOW', 'x.rem(y)', 'of_word (mod_value (word x) (word y))')
binary('0x07', 'SMOD', 'LOW', 'x.smod(y)', 'of_word (smod_value (word x) (word y))')
ternary('0x08', 'ADDMOD', 'MID', 'U256::addmod(x, y, n)', 'of_word (addmod_value (word x) (word y) (word n))')
ternary('0x09', 'MULMOD', 'MID', 'U256::mulmod(x, y, n)', 'of_word (mulmod_value (word x) (word y) (word n))')
binary('0x0b', 'SIGNEXTEND', 'LOW', 'U256::signextend(x, y)', 'of_word (signextend_value (word x) (word y))')
binary('0x10', 'LT', 'VERY_LOW', 'U256::from_bool(x.lt(y))', 'of_word (cond (ltb (word x) (word y)) 1 0)')
binary('0x11', 'GT', 'VERY_LOW', 'U256::from_bool(x.gt(y))', 'of_word (cond (ltb (word y) (word x)) 1 0)')
binary('0x12', 'SLT', 'VERY_LOW', 'U256::from_bool(x.slt(y))', 'of_word (slt_value (word x) (word y))')
binary('0x13', 'SGT', 'VERY_LOW', 'U256::from_bool(x.sgt(y))', 'of_word (slt_value (word y) (word x))')
binary('0x14', 'EQ', 'VERY_LOW', 'U256::from_bool(x.eq(y))', 'of_word (cond (eqb (word x) (word y)) 1 0)')
unary('0x15', 'ISZERO', 'VERY_LOW', 'U256::from_bool(x.is_zero())', 'of_word (cond (eqb (word x) 0) 1 0)')
binary('0x16', 'AND', 'VERY_LOW', 'x.and(y)', 'of_word (bit_and (word x) (word y))')
binary('0x17', 'OR', 'VERY_LOW', 'x.or(y)', 'of_word (bit_or (word x) (word y))')
binary('0x18', 'XOR', 'VERY_LOW', 'x.xor(y)', 'of_word (bit_xor (word x) (word y))')
unary('0x19', 'NOT', 'VERY_LOW', 'x.not()', 'of_word (not_value (word x))')
binary('0x1a', 'BYTE', 'VERY_LOW', 'U256::byte(x, y)', 'of_word (byte_value (word x) (word y))')
binary('0x1b', 'SHL', 'VERY_LOW', 'U256::shl(x, y)', 'of_word (shl_value (word x) (word y))')
binary('0x1c', 'SHR', 'VERY_LOW', 'U256::shr(x, y)', 'of_word (shr_value (word x) (word y))')
binary('0x1d', 'SAR', 'VERY_LOW', 'U256::sar(x, y)', 'of_word (sar_value (word x) (word y))')
unary('0x1e', 'CLZ', 'LOW', 'x.clz()', 'of_word (clz_value (word x))')
fresh('0x30', 'ADDRESS', 'message.current_target', 'message.now.current_target', 'known.args.message.now.current_target')
fresh('0x33', 'CALLER', 'message.caller', 'message.now.caller', 'known.args.message.now.caller')
fresh('0x34', 'CALLVALUE', 'message.value', 'message.now.value', 'known.args.message.now.value')
fresh('0x36', 'CALLDATASIZE', 'length(message.data.len())', 'u256specs.of_word (length message.now.«data»)', 'of_word (length known.args.message.now.«data»)')
fresh('0x38', 'CODESIZE', 'length(code.len())', 'u256specs.of_word (length message.now.code)', 'of_word (length known.args.message.now.code)')
fresh('0x3d', 'RETURNDATASIZE', 'length(frame.return_data.len())', 'u256specs.of_word (length frame.old.return_data)', 'of_word (length known.steps.frame.return_data)')
arm('0x50', 'POP', '''let len = frame.stack.len();
if gas >= BASE && len >= 1 {
    frame.stack.pop();
    gas -= BASE;
    pc += 1;
    continue;
}''', [dict(kind='pop', op=0x50)])
arm('0x56', 'JUMP, to a valid destination', '''let len = frame.stack.len();
if gas >= MID && len >= 1 {
    let to = item(&frame.stack, len - 1);
    let target = position(to);
    if frame.is_jump_destination(target) {
        frame.stack.pop();
        gas -= MID;
        pc = target;
        continue;
    }
}''', [dict(kind='jump', op=0x56)])
arm('0x57', 'JUMPI, when it does not jump or jumps to a valid destination', '''let len = frame.stack.len();
if gas >= HIGH && len >= 2 {
    let to = item(&frame.stack, len - 1);
    let test = item(&frame.stack, len - 2);
    if test.is_zero() {
        frame.stack.truncate(len - 2);
        gas -= HIGH;
        pc += 1;
        continue;
    }
    let target = position(to);
    if frame.is_jump_destination(target) {
        frame.stack.truncate(len - 2);
        gas -= HIGH;
        pc = target;
        continue;
    }
}''', [dict(kind='jumpi_stay', op=0x57), dict(kind='jumpi_go', op=0x57)])
fresh('0x58', 'PC', 'length(pc)', 'u256specs.of_word pc', 'of_word known.steps.pc')
fresh('0x59', 'MSIZE', 'length(frame.memory.len())', 'u256specs.of_word (length frame.old.memory)', 'of_word (length known.steps.frame.memory)')
arm('0x5a', 'GAS: what is left after its own cost', '''let len = frame.stack.len();
if gas >= BASE && len < LIMIT {
    gas -= BASE;
    let value = U256::from_u64(gas);
    prove! { value ≡ u256specs.of_word gas };
    frame.stack.push(value);
    pc += 1;
    continue;
}''', [dict(kind='gas', op=0x5a)])
arm('0x5b', 'JUMPDEST', '''if gas >= JUMPDEST {
    gas -= JUMPDEST;
    pc += 1;
    continue;
}''', [dict(kind='jumpdest', op=0x5b)])
arm('0x5f', 'PUSH0', '''let len = frame.stack.len();
if gas >= BASE && len < LIMIT {
    let value = U256::ZERO;
    prove! { value ≡ specs.zero };
    frame.stack.push(value);
    gas -= BASE;
    pc += 1;
    continue;
}''', [dict(kind='push0', op=0x5f)])
for depth in range(16):
    arm(f'0x{0x80 + depth:02x}', 'DUP1 to DUP16' if depth == 0 else '', f'''let len = frame.stack.len();
if gas >= VERY_LOW && {depth} < len && len < LIMIT {{
    let value = item_apart(&frame.stack, len - 1 - {depth});
    frame.stack.push(value);
    gas -= VERY_LOW;
    pc += 1;
    continue;
}}''', [dict(kind='dup', op=0x80 + depth, depth=depth)])
for depth in range(1, 17):
    arm(f'0x{0x8f + depth:02x}', 'SWAP1 to SWAP16' if depth == 1 else '', f'''let len = frame.stack.len();
if gas >= VERY_LOW && {depth} < len {{
    swap_items(&mut frame.stack, len, {depth});
    gas -= VERY_LOW;
    pc += 1;
    continue;
}}''', [dict(kind='swap', op=0x8f + depth, depth=depth)])

arm('0x35', 'CALLDATALOAD, when the whole word is inside the data', '''let len = frame.stack.len();
if gas >= VERY_LOW && len >= 1 && len <= LIMIT {
    let x = item(&frame.stack, len - 1);
    let start = position(x);
    if let Some(value) = word_at(&message.data, start) {
        put_1(&mut frame.stack, len, value);
        gas -= VERY_LOW;
        pc += 1;
        continue;
    }
}''', [dict(kind='calldataload', op=0x35)])
arm('0x51', 'MLOAD, when the memory already holds the word', '''let len = frame.stack.len();
if gas >= VERY_LOW && len >= 1 && len <= LIMIT {
    let x = item(&frame.stack, len - 1);
    if let Some(start) = small(x) {
        let size = frame.memory.len();
        if frame.size_with(size, start, 32) == size {
            if let Some(value) = word_at(&frame.memory, start) {
                put_1(&mut frame.stack, len, value);
                gas -= VERY_LOW;
                pc += 1;
                continue;
            }
        }
    }
}''', [dict(kind='mload', op=0x51)])
arm('0x52', 'MSTORE, when the memory already has the room or the frame can pay for it', '''let len = frame.stack.len();
if gas >= VERY_LOW && len >= 2 {
    let x = item(&frame.stack, len - 1);
    if let Some(start) = small(x) {
        let size = frame.memory.len();
        if frame.size_with(size, start, 32) == size && holds_word(&frame.memory, start) {
            let value = item(&frame.stack, len - 2);
            write_word(&mut frame.memory, start, value);
            frame.stack.pop();
            frame.stack.pop();
            gas -= VERY_LOW;
            pc += 1;
            continue;
        }
        // MSTORE that grows the memory, when the frame can pay for it. (A memory of 2^36
        // bytes is more than any frame can pay for.)
        let grown = frame.size_with(size, start, 32);
        if size <= 0x1000000000 && grown >= 32 && start <= grown - 32 {
            let cost = frame.extension_cost(grown);
            if gas - VERY_LOW >= cost {
                let value = item(&frame.stack, len - 2);
                frame.extend(grown);
                write_word(&mut frame.memory, start, value);
                frame.stack.pop();
                frame.stack.pop();
                gas = gas - VERY_LOW - cost;
                pc += 1;
                continue;
            }
        }
    }
}''', [dict(kind='mstore', op=0x52), dict(kind='mstore_grows', op=0x52)])
arm('0x53', 'MSTORE8, when the memory already has the room', '''let len = frame.stack.len();
if gas >= VERY_LOW && len >= 2 {
    let x = item(&frame.stack, len - 1);
    if let Some(start) = small(x) {
        let size = frame.memory.len();
        if frame.size_with(size, start, 1) == size && start < size {
            let value = item(&frame.stack, len - 2);
            // The last of the word's 32 big-endian bytes.
            write_byte(&mut frame.memory, start, (value.w0 % 256) as u8);
            frame.stack.pop();
            frame.stack.pop();
            gas -= VERY_LOW;
            pc += 1;
            continue;
        }
    }
}''', [dict(kind='mstore8', op=0x53)])
arm('0x60', 'PUSH1, when the code holds the byte', '''let len = frame.stack.len();
if gas >= VERY_LOW && len < LIMIT {
    if let Some(byte) = code.get(pc + 1) {
        let value = U256::from_u64(*byte as u64);
        prove! { (pc + 1 < length message.now.code) × (value ≡ u256specs.of_word (get_or message.now.code (pc + 1) 0)) };
        frame.stack.push(value);
        gas -= VERY_LOW;
        pc += 2;
        continue;
    }
}''', [dict(kind='push1', op=0x60)])
for count in range(2, 33):
    arm(f'0x{0x5f + count:02x}', 'PUSH2 to PUSH32, when the code holds the data' if count == 2 else '', f'''let end = pc + {count + 1};
let len = frame.stack.len();
if gas >= VERY_LOW && len < LIMIT {{
    if let Some(value) = immediate(code, end, {count}) {{
        frame.stack.push(value);
        gas -= VERY_LOW;
        pc = end;
        continue;
    }}
}}''', [dict(kind='push', op=0x5f + count, count=count)])

arm('0x5e', 'MCOPY of a range that is not empty, when the memory already holds both ranges', '''let len = frame.stack.len();
if len >= 3 {
    let to = item(&frame.stack, len - 1);
    let from = item(&frame.stack, len - 2);
    let count = item(&frame.stack, len - 3);
    if let Some(destination) = small(to) {
        if let Some(source) = small(from) {
            if let Some(size) = small(count) {
                let have = frame.memory.len();
                if size >= 1
                    && frame.size_with(have, source, size) == have
                    && frame.size_with(have, destination, size) == have
                    && source + size <= have
                    && destination + size <= have
                {
                    let cost = copy_cost(size);
                    if gas >= cost {
                        copy_bytes(&mut frame.memory, source, destination, size);
                        frame.stack.truncate(len - 3);
                        gas -= cost;
                        pc += 1;
                        continue;
                    }
                }
            }
        }
    }
}''', [dict(kind='mcopy', op=0x5e)])

arms.sort(key=lambda a: int(a[0].split('=>')[0].split()[-1], 16))
text = HEAD
descs = {}
for t, ds in arms:
    k = 0
    for l in t.split('\n')[:-1]:
        text += l + '\n'
        if l.strip() == 'continue;':
            descs[text.count('\n')] = ds[k]
            k += 1
    assert k == len(ds)
text += TAIL
open(out, 'w').write(text)
json.dump(descs, open(armsout, 'w'), indent=0)
