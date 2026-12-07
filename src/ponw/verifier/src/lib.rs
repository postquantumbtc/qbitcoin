use risc0_zkvm::{sha::Digestible, ReceiptClaim, SuccinctReceipt, Unknown, VerifierContext};

// Verifiers and miners use the same protocol constant.
include!("image_id.rs");

pub fn verify(seed: &[u8; 32], product: &[u8; 32], bytes: &[u8]) -> bool {
    if bytes.is_empty() || bytes.len() > 384 * 1024 {
        return false;
    }
    let Ok(receipt) = borsh::from_slice::<SuccinctReceipt<Unknown>>(bytes) else {
        return false;
    };
    let journal = [seed.as_slice(), product.as_slice()].concat();
    // Build the consensus context from constants. The SDK default also reads
    // the process's development-mode environment variable.
    let context = VerifierContext::empty()
        .with_suites(VerifierContext::default_hash_suites())
        .with_succinct_verifier_parameters(Default::default());
    receipt.hashfn == "poseidon2"
        && receipt.control_inclusion_proof.digests.len() == 8
        && receipt.claim.digest() == ReceiptClaim::ok(IMAGE_ID, journal).digest()
        && receipt.verify_integrity_with_context(&context).is_ok()
}

/// Called by Core with two 32-byte digests and a size-checked proof.
/// # Safety
/// Each pointer must reference readable memory for its declared length.
#[no_mangle]
pub unsafe extern "C" fn qbit_ponw_verify(
    seed: *const [u8; 32],
    product: *const [u8; 32],
    bytes: *const u8,
    len: usize,
) -> bool {
    std::panic::catch_unwind(|| verify(&*seed, &*product, std::slice::from_raw_parts(bytes, len)))
        .unwrap_or(false)
}
