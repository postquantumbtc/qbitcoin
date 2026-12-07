use risc0_zkvm::{default_prover, ExecutorEnv, InnerReceipt, ProverOpts};
use std::{env, error::Error, io::Write};

const GUEST: &[u8] = include_bytes!("../guest/ponw-v1.bin");

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [seed, product] = args.as_slice() else {
        return Err("Usage: qbit-ponw-prove SEED_HEX PRODUCT_DIGEST_HEX".into());
    };
    let seed: [u8; 32] = hex::decode(seed)?.try_into().map_err(|_| "Invalid seed")?;
    let product: [u8; 32] = hex::decode(product)?
        .try_into()
        .map_err(|_| "Invalid product digest")?;
    if risc0_zkvm::compute_image_id(GUEST)?.as_words() != qbit_ponw_verifier::IMAGE_ID {
        return Err("The bundled guest does not match the PoNW v1 image ID".into());
    }
    let env = ExecutorEnv::builder().write_slice(&seed).build()?;
    let receipt = default_prover()
        .prove_with_opts(env, GUEST, &ProverOpts::succinct())?
        .receipt;
    let InnerReceipt::Succinct(proof) = receipt.inner else {
        return Err("Expected a succinct STARK receipt".into());
    };
    let bytes = borsh::to_vec(&proof.into_unknown())?;
    if !qbit_ponw_verifier::verify(&seed, &product, &bytes) {
        return Err("The proved product does not match the mining result".into());
    }
    std::io::stdout().lock().write_all(&bytes)?;
    Ok(())
}
