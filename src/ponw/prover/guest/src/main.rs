#![no_main]
use risc0_zkvm::{
    guest::env,
    sha::{Impl, Sha256},
};

risc0_zkvm::guest::entry!(main);
const SIDE: usize = 64;

fn operand(seed: &[u8; 32], side: u8) -> Vec<i32> {
    let mut input = [0u8; 37];
    input[..32].copy_from_slice(seed);
    input[32] = side;
    let mut matrix = Vec::with_capacity(SIDE * SIDE);
    for counter in 0..(SIDE * SIDE / 32) as u32 {
        input[33..].copy_from_slice(&counter.to_le_bytes());
        matrix.extend(
            Impl::hash_bytes(&input)
                .as_bytes()
                .iter()
                .map(|&b| i32::from(b as i8)),
        );
    }
    matrix
}

fn main() {
    let mut seed = [0u8; 32];
    env::read_slice(&mut seed);
    let left = operand(&seed, 0);
    let right = operand(&seed, 1);
    let mut columns = vec![0i32; SIDE * SIDE];
    for (k, row) in right.chunks_exact(SIDE).enumerate() {
        for (j, &value) in row.iter().enumerate() {
            columns[j * SIDE + k] = value;
        }
    }
    let mut encoded = Vec::with_capacity(SIDE * SIDE * 4);
    for row in left.chunks_exact(SIDE) {
        for col in columns.chunks_exact(SIDE) {
            let value: i32 = row.iter().zip(col).map(|(a, b)| a * b).sum();
            encoded.extend_from_slice(&value.to_le_bytes());
        }
    }
    env::commit_slice(&seed);
    env::commit_slice(Impl::hash_bytes(&encoded).as_bytes());
}
