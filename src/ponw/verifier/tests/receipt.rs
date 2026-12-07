use qbit_ponw_verifier::verify;
use std::time::Instant;

const RECEIPT: &[u8] = include_bytes!("data/ascending-seed.stark");
const PRODUCT: [u8; 32] = [
    0x46, 0x97, 0xf3, 0x60, 0x5b, 0x1e, 0x40, 0x9f, 0x90, 0x2a, 0x23, 0xed, 0x4b, 0xdb, 0x9d, 0x76,
    0x58, 0x88, 0x6a, 0x6c, 0x61, 0x23, 0x04, 0x36, 0xed, 0xe5, 0x72, 0xf2, 0xcd, 0xb1, 0xc3, 0x4c,
];

#[test]
fn real_receipt_and_rejections() {
    let seed = std::array::from_fn(|i| i as u8);
    assert!(verify(&seed, &PRODUCT, RECEIPT));
    assert!(!verify(&[0; 32], &PRODUCT, RECEIPT));
    assert!(!verify(&seed, &[0; 32], RECEIPT));
    assert!(!verify(&seed, &PRODUCT, &RECEIPT[0..32]));
    let mut altered = RECEIPT.to_vec();
    altered[1024] ^= 1;
    assert!(!verify(&seed, &PRODUCT, &altered));
    assert!(!verify(&seed, &PRODUCT, &[0xff; 32]));
}

#[test]
#[ignore = "CPU measurement"]
fn measure_receipt() {
    let seed = std::array::from_fn(|i| i as u8);
    let mut samples = Vec::new();
    for _ in 0..51 {
        let start = Instant::now();
        assert!(verify(&seed, &PRODUCT, RECEIPT));
        samples.push(start.elapsed().as_micros());
    }
    samples.sort_unstable();
    println!(
        "CPU STARK verification, 51 samples: p50 {} us, p95 {} us",
        samples[25], samples[48]
    );
}
