#[cfg(feature = "rebuild-guest")]
mod pinned {
    include!("../verifier/src/image_id.rs");
}

#[cfg(feature = "rebuild-guest")]
fn main() {
    let methods = risc0_build::embed_methods();
    assert_eq!(methods.len(), 1);
    assert_eq!(
        methods[0].image_id.as_words(),
        pinned::IMAGE_ID,
        "PoNW guest image ID mismatch"
    );
}

#[cfg(not(feature = "rebuild-guest"))]
fn main() {}
