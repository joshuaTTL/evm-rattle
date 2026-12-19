#!/usr/bin/env python3
"""Writes interp/fast/proofs/FastRun.antt: the answers for the goals of `local::run` and its helpers.
Usage: ans.py DEVLOG ARMS.json fixed.antt OUT
The names of an arm's facts are read from the output of the `.dev` tool."""
import sys, json, re
log, armsfile, fixedfile, out = sys.argv[1:5]
arms = {int(k): v for k, v in json.load(open(armsfile)).items()}

# The facts that each goal of `local-run` knows, in order.
known = []
goals = {}
inside = False
for line in open(log):
    if line.startswith('error: `local-run`'):
        inside = True
        continue
    if inside and line.startswith('error:'):
        inside = False
    if not inside:
        continue
    m = re.match(r'^      -- no longer known: (.*)$', line)
    if m:
        gone = set(n.strip() for n in m.group(1).split(','))
        known = [n for n in known if n not in gone]
        continue
    m = re.match(r'^      ([A-Za-z0-9_?-]+) : ', line)
    if m:
        known.append(m.group(1))
        continue
    m = re.match(r'^    goal ([A-Za-z0-9_-]+), line (\d+) : ', line)
    if m:
        goals[m.group(1)] = (int(m.group(2)), list(known))

HELD = '(held b known.steps.pc known.steps.gas)'
B = 'b known.steps.pc known.steps.gas'

def answer(goal, line, names):
    d = arms[line]
    names = names[names.index('prove') + 1:]
    def first(prefix, k=0):
        found = [n for n in names if n == prefix or n.startswith(prefix + '-')]
        if len(found) <= k:
            raise Exception(f'{goal} (line {line}, {d}): no fact {prefix} #{k} among {names}')
        return 'known.' + found[k]
    kind, op = d['kind'], d['op']
    pre = ''
    runs = 'refl'
    code = 'known.args.message.now.code'
    inop = first(f'in_{op}')
    small = 'known.prove.2'
    if kind in ('binary', 'unary', 'ternary'):
        count = {'unary': 1, 'binary': 2, 'ternary': 3}[kind]
        it = f"{kind} {d['cost']} {d['fn']} {HELD}"
        blanks = ' '.join(['_'] * (count + 4))
        items = ' '.join(first('item', k) + '.ensures.value' for k in range(count))
        goes = (f"{kind}_goes {d['cost']} {d['fn']} {B} {first('len-len')}.result {blanks}\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is {first('if-len', 1)}.is\n"
                f"      {items} {first('prove')}\n"
                f"      {first('put_' + str(count))}.ensures.value known.gas.is known.pc.is")
    elif kind == 'fresh':
        it = f"constant {HELD} 2 ({d['value']})"
        goes = (f"fresh_goes {B} {first('len-len')}.result _ ({d['value']}) _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is {first('prove')}\n"
                f"      {first('push')}.ensures.value known.gas.is known.pc.is")
    elif kind == 'gas':
        it = f"GAS {HELD}"
        goes = (f"gas_goes {B} {first('len-len')}.result _ _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is known.gas.is {first('prove')}\n"
                f"      {first('push')}.ensures.value known.pc.is")
    elif kind == 'push0':
        it = f"push_n known.args.message.now.code 0 {HELD}"
        goes = (f"push0_goes known.args.message.now.code {B} {first('len-len')}.result _ _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is {first('prove')}\n"
                f"      {first('push')}.ensures.value known.gas.is known.pc.is")
    elif kind == 'pop':
        it = f"POP {HELD}"
        goes = (f"pop_goes {B} {first('len-len')}.result _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is\n"
                f"      {first('pop')}.ensures.rest known.gas.is known.pc.is")
    elif kind == 'jumpdest':
        it = f"JUMPDEST {HELD}"
        goes = f"jumpdest_goes {B} _ _ {small} {first('if-gas')}.is known.gas.is known.pc.is"
    elif kind == 'jump':
        it = f"JUMP {HELD}"
        goes = (f"jump_goes {B} {first('len-len')}.result _ _ _ _ _\n"
                f"      {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is\n"
                f"      {first('item')}.ensures.value {first('position')}.ensures.value\n"
                f"      {first('is_jump_destination')}.ensures.value {first('if-is_jump_destination')}.is\n"
                f"      {first('pop')}.ensures.rest known.gas.is")
    elif kind == 'jumpi_stay':
        it = f"JUMPI {HELD}"
        goes = (f"jumpi_stays {B} {first('len-len')}.result _ _ _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is\n"
                f"      {first('item', 1)}.ensures.value {first('is_zero')}.ensures.value {first('if-is_zero')}.is\n"
                f"      {first('truncate')}.ensures.keeps known.gas.is known.pc.is")
    elif kind == 'jumpi_go':
        it = f"JUMPI {HELD}"
        goes = (f"jumpi_goes {B} {first('len-len')}.result _ _ _ _ _ _ _\n"
                f"      {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is\n"
                f"      {first('item', 0)}.ensures.value {first('item', 1)}.ensures.value\n"
                f"      {first('is_zero')}.ensures.value {first('if-is_zero')}.is\n"
                f"      {first('position')}.ensures.value {first('is_jump_destination')}.ensures.value {first('if-is_jump_destination')}.is\n"
                f"      {first('truncate')}.ensures.keeps known.gas.is")
    elif kind == 'dup':
        it = f"dup_n {d['depth']} {HELD}"
        goes = (f"dup_goes {d['depth']} {B} {first('len-len')}.result _ _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is {first('if-len', 1)}.is\n"
                f"      {first('item_apart')}.ensures.value {first('push')}.ensures.value known.gas.is known.pc.is")
    elif kind == 'swap':
        it = f"swap_n {d['depth']} {HELD}"
        goes = (f"swap_goes {d['depth']} {B} {first('len-len')}.result _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is\n"
                f"      {first('swap_items')}.ensures.value known.gas.is known.pc.is")
    elif kind == 'calldataload':
        data = 'known.args.message.now.data'
        fn = f"(λ x. of_word (of_big_endian (buffer_read {data} (position x) 32) % M))"
        pre = (f"  let read = {first('word_at')}.ensures.some {first('in-Some-word_at')}.field-0 {first('in-Some-word_at')}.is in\n"
               f"  let same : {first('deref')}.result.now ≡ {data} = grind (with_elements, {first('deref')}.ensures.value) in\n")
        it = f"unary 3 {fn} {HELD}"
        goes = (f"unary_goes 3 {fn} {B} {first('len-len')}.result _ _ _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is {first('if-len', 1)}.is\n"
                f"      {first('item')}.ensures.value\n"
                f"      (calldata_value {data} {first('deref')}.result.now {first('position')}.result _ _ same {first('position')}.ensures.value read)\n"
                f"      {first('put_1')}.ensures.value known.gas.is known.pc.is")
    elif kind in ('mload', 'mstore', 'mstore8'):
        near = f"(sym {first('small')}.ensures.value ∙ {first('in-Some-small')}.is)"
        sizes = (f"{first('len-size')}.ensures.value {first('size_with')}.ensures.value {first('if-size_with')}.is")
        place = f"{first('in-Some-small')}.field-0 {first('len-size')}.result {first('size_with')}.result"
        if kind == 'mload':
            pre = (f"  let read = {first('word_at')}.ensures.some {first('in-Some-word_at')}.field-0 {first('in-Some-word_at')}.is in\n"
                   f"  let same : {first('deref')}.result.now ≡ known.steps.frame.memory = grind (with_elements, {first('deref')}.ensures.value) in\n")
            it = f"MLOAD {HELD}"
            goes = (f"mload_goes b {first('deref')}.result.now known.steps.pc known.steps.gas {first('len-len')}.result _ _ {place} _ _ _\n"
                    f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is {first('if-len', 1)}.is\n"
                    f"      {first('item')}.ensures.value {near}\n"
                    f"      {sizes}\n"
                    f"      same read {first('put_1')}.ensures.value known.gas.is known.pc.is")
        elif kind == 'mstore':
            it = f"MSTORE {HELD}"
            goes = (f"mstore_goes {B} {first('len-len')}.result _ _ {place} _ _ _ _ _\n"
                    f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is\n"
                    f"      {first('item', 0)}.ensures.value {near}\n"
                    f"      {sizes}\n"
                    f"      {first('item', 1)}.ensures.value {first('write_word')}.ensures.value\n"
                    f"      {first('pop', 0)}.ensures.rest {first('pop', 1)}.ensures.rest known.gas.is known.pc.is")
        else:
            it = f"MSTORE8 {HELD}"
            goes = (f"mstore8_goes {B} {first('len-len')}.result _ _ {place} _ _ _ _ _ _\n"
                    f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is\n"
                    f"      {first('item', 0)}.ensures.value {near}\n"
                    f"      {sizes} {first('if-start')}.is\n"
                    f"      {first('item', 1)}.ensures.value refl {first('write_byte')}.ensures.value\n"
                    f"      {first('pop', 0)}.ensures.rest {first('pop', 1)}.ensures.rest known.gas.is known.pc.is")
    elif kind == 'mstore_grows':
        near = f"(sym {first('small')}.ensures.value ∙ {first('in-Some-small')}.is)"
        e = f"{first('borrow-extend')}.new"
        it = f"MSTORE {HELD}"
        goes = (f"mstore_grows b {e} known.steps.pc known.steps.gas {first('len-len')}.result _ _ "
                f"{first('in-Some-small')}.field-0 {first('len-size')}.result {first('size_with-grown')}.result "
                f"{first('extension_cost')}.result _ _ _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is\n"
                f"      {first('item', 0)}.ensures.value {near}\n"
                f"      {first('len-size')}.ensures.value {first('size_with-grown')}.ensures.value {first('if-size')}.is\n"
                f"      {first('extension_cost')}.ensures.cost {first('if-gas-cost')}.is {first('extend')}.ensures.step\n"
                f"      {first('item', 1)}.ensures.value {first('write_word')}.ensures.value\n"
                f"      {first('pop', 0)}.ensures.rest {first('pop', 1)}.ensures.rest known.gas.is known.pc.is")
        runs = (f"(grown_runs b {e} {first('size_with-grown')}.result {first('extend')}.ensures.step)")
    elif kind == 'push1':
        it = f"push_n {code} 1 {HELD}"
        goes = (f"push1_goes {code} {B} {first('len-len')}.result _ _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is {first('prove')}\n"
                f"      {first('push')}.ensures.value known.gas.is known.pc.is")
    elif kind == 'push':
        count = d['count']
        pre = (f"  let read = {first('immediate')}.ensures.some {first('in-Some-immediate')}.field-0 {first('in-Some-immediate')}.is in\n"
               f"  let same : known.deref-code.result.now ≡ {code} = grind (with_elements, known.deref-code.ensures.value) in\n"
               f"  let low : 1 ≤ {count} = omega in\n"
               f"  let high : {count} ≤ 32 = omega in\n")
        it = f"push_n {code} {count} {HELD}"
        goes = (f"push_goes {code} known.deref-code.result.now {count} {B} {first('len-len')}.result {first('end')}.result _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-gas')}.is {first('if-len', 0)}.is low high\n"
                f"      same {first('end')}.is read {first('push')}.ensures.value known.gas.is")
    elif kind == 'mcopy':
        it = f"MCOPY {HELD}"
        nears = ' '.join(f"(sym {first('small', k)}.ensures.value ∙ {first('in-Some-small', k)}.is)" for k in range(3))
        goes = (f"mcopy_goes {B} {first('len-len')}.result _ _ _\n"
                f"      {first('in-Some-small', 0)}.field-0 {first('in-Some-small', 1)}.field-0 {first('in-Some-small', 2)}.field-0\n"
                f"      {first('len-have')}.result {first('size_with', 0)}.result {first('size_with', 1)}.result {first('copy_cost')}.result _ _ _ _\n"
                f"      {small} {first('len-len')}.ensures.value {first('if-len', 0)}.is\n"
                f"      {first('item', 0)}.ensures.value {first('item', 1)}.ensures.value {first('item', 2)}.ensures.value\n"
                f"      {nears}\n"
                f"      {first('len-have')}.ensures.value {first('if-size')}.is\n"
                f"      {first('size_with', 0)}.ensures.value {first('if-size_with', 0)}.is\n"
                f"      {first('size_with', 1)}.ensures.value {first('if-size_with', 1)}.is\n"
                f"      {first('if-source')}.is {first('if-destination')}.is\n"
                f"      {first('copy_cost')}.ensures.value {first('if-gas')}.is\n"
                f"      {first('copy_bytes')}.ensures.value {first('truncate')}.ensures.keeps known.gas.is known.pc.is")
    else:
        raise Exception(kind)
    return (f"-- 0x{op:02x}, {kind}\n"
            f"pub local-run-{goal} : goal.local-run-{goal}-goal\n"
            f"local-run-{goal} known =\n"
            f"  let b = known.steps.frame in\n{pre}"
            f"  next known.args.env.now known.args.message.now known.args.frame.old {HELD}\n"
            f"    known.in-Some.field-0.now {op} ({it}) _\n"
            f"    known.steps.invariant known.prove {inop}.is refl refl\n"
            f"    ({goes})\n"
            f"    {runs}\n")

text = open(fixedfile).read()

def claim(goal, names):
    """The answer for the `prove!` of the PUSH1 arm."""
    def last(prefix):
        found = [n for n in names if n == prefix or n.startswith(prefix + '-')]
        return 'known.' + found[-1]
    code = 'known.args.message.now.code'
    at = f"(get_or {code} (known.steps.pc + 1) 0)"
    word = last('from_u64')
    return (f"-- PUSH1: the byte that the arm reads is in the code, and its word is the one of the specification.\n"
            f"pub local-run-{goal} : goal.local-run-{goal}-goal\n"
            f"local-run-{goal} known =\n"
            f"  let got = rw {last('in-Some-get')}.is at {last('get')}.ensures.value in\n"
            f"  let same : known.deref-code.result.now ≡ {code} = grind (with_elements, known.deref-code.ensures.value) in\n"
            f"  let inside : known.steps.pc + 1 < length {code} = grind only (got.0, same) in\n"
            f"  let byte : {last('in-Some-get')}.field-0.now ≡ {at} = grind (with_elements, got.0, got.1, same) in\n"
            f"  let value = of_word_is {word}.result {at} {word}.range-w0 {word}.range-w1 {word}.range-w2 {word}.range-w3\n"
            f"    ({word}.ensures.value ∙ byte) in\n"
            f"  (inside, value)\n")
last = None
done = 0
for goal, (line, names) in goals.items():
    if goal.startswith('prove-in-Some'):
        text += '\n' + claim(goal, names)
    if goal.startswith('steps-preserved'):
        if line in arms:
            text += '\n' + answer(goal, line, names)
            done += 1
        else:
            last = goal
text = text.replace('@AFTER@', last or 'steps-preserved-none')
open(out, 'w').write(text)
print('arms answered:', done, 'of', len(arms), '; after local:', last)
