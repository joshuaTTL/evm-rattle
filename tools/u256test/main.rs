// Development aid, never shipped: checks the u256 crate against test vectors on standard input.
use std::io::BufRead;
use u256::{U256, U512};

fn parse(s: &str) -> U256 {
    let mut limbs = [0u64; 4];
    let digits: Vec<u8> = s.bytes().collect();
    let mut bit = 0;
    for &d in digits.iter().rev() {
        let v = (d as char).to_digit(16).unwrap() as u64;
        limbs[bit / 64] |= v << (bit % 64);
        bit += 4;
    }
    U256::new(limbs[0], limbs[1], limbs[2], limbs[3])
}

fn show(x: U256) -> String {
    format!("{:016x}{:016x}{:016x}{:016x}", x.w3, x.w2, x.w1, x.w0)
}

fn main() {
    let mut total = 0u64;
    let mut failed = 0u64;
    for line in std::io::stdin().lock().lines() {
        let line = line.unwrap();
        let (left, right) = line.split_once(" = ").unwrap();
        let mut left = left.split(' ');
        let op = left.next().unwrap();
        let a: Vec<U256> = left.map(parse).collect();
        let want: Vec<U256> = right.split(' ').map(parse).collect();
        let b = |x: bool| U256::from_bool(x);
        let got: Vec<U256> = match op {
            "add" => vec![a[0].add(a[1])],
            "sub" => vec![a[0].sub(a[1])],
            "mul" => vec![a[0].mul(a[1])],
            "mulwide" => {
                let p = a[0].mul_wide(a[1]);
                vec![p.lo, p.hi]
            }
            "div" => vec![a[0].div(a[1])],
            "rem" => vec![a[0].rem(a[1])],
            "longdiv" => {
                let (q, r) = u256::long_division(a[0], a[1]);
                vec![q, r]
            }
            "longrem" => vec![u256::long_remainder(U512 { lo: a[0], hi: a[1] }, a[2])],
            "sdiv" => vec![a[0].sdiv(a[1])],
            "smod" => vec![a[0].smod(a[1])],
            "addmod" => vec![U256::addmod(a[0], a[1], a[2])],
            "mulmod" => vec![U256::mulmod(a[0], a[1], a[2])],
            "exp" => vec![U256::exp(a[0], a[1])],
            "signextend" => vec![U256::signextend(a[0], a[1])],
            "lt" => vec![b(a[0].lt(a[1]))],
            "gt" => vec![b(a[0].gt(a[1]))],
            "slt" => vec![b(a[0].slt(a[1]))],
            "sgt" => vec![b(a[0].sgt(a[1]))],
            "eq" => vec![b(a[0].eq(a[1]))],
            "iszero" => vec![b(a[0].is_zero())],
            "and" => vec![a[0].and(a[1])],
            "or" => vec![a[0].or(a[1])],
            "xor" => vec![a[0].xor(a[1])],
            "not" => vec![a[0].not()],
            "byte" => vec![U256::byte(a[0], a[1])],
            "shl" => vec![U256::shl(a[0], a[1])],
            "shr" => vec![U256::shr(a[0], a[1])],
            "sar" => vec![U256::sar(a[0], a[1])],
            "clz" => vec![a[0].clz()],
            "bitlen" => vec![U256::from_u64(a[0].bit_length() as u64)],
            _ => panic!("unknown op {op}"),
        };
        total += 1;
        let same = got.len() == want.len() && got.iter().zip(want.iter()).all(|(x, y)| x.eq(*y));
        if !same {
            failed += 1;
            if failed <= 20 {
                println!("FAIL {line}\n  got {}", got.iter().map(|x| show(*x)).collect::<Vec<_>>().join(" "));
            }
        }
    }
    println!("u256 vectors: {total} checked, {failed} failed");
    if failed != 0 {
        std::process::exit(1);
    }
}
