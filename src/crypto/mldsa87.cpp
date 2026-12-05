// Copyright (c) 2026 The Qbitcoin developers
// Distributed under the MIT software license, see the accompanying file COPYING.

#include <crypto/mldsa87.h>

#include <crypto/mldsa-native/mldsa_native.h>
#include <crypto/sha256.h>
#include <support/cleanse.h>

namespace mldsa87 {
static_assert(SEED_SIZE == MLDSA87_SEEDBYTES && PUBKEY_SIZE == MLDSA87_PUBLICKEYBYTES && SIG_SIZE == MLDSA87_BYTES);

namespace {
struct ExpandedKey {
    std::array<unsigned char, MLDSA87_SECRETKEYBYTES> bytes;
    ~ExpandedKey() { memory_cleanse(bytes.data(), bytes.size()); }
};
// Pure ML-DSA, empty context (FIPS 204, algorithms 2 and 3).
constexpr unsigned char PREFIX[]{0, 0};
} // namespace

uint256 Commitment(std::span<const unsigned char> bytes)
{
    uint256 id;
    CSHA256().Write(bytes.data(), bytes.size()).Finalize(id.begin());
    return id;
}

bool PublicKey(std::span<const unsigned char> seed, PubKey& pubkey)
{
    ExpandedKey sk;
    return seed.size() == SEED_SIZE && PQCP_MLDSA_NATIVE_MLDSA87_keypair_internal(pubkey.data(), sk.bytes.data(), seed.data()) == 0;
}

bool Sign(std::span<const unsigned char> seed, const uint256& message,
          std::span<const unsigned char, 32> randomness, PubKey& pubkey, Signature& sig)
{
    ExpandedKey sk;
    return seed.size() == SEED_SIZE &&
           PQCP_MLDSA_NATIVE_MLDSA87_keypair_internal(pubkey.data(), sk.bytes.data(), seed.data()) == 0 &&
           PQCP_MLDSA_NATIVE_MLDSA87_signature_internal(sig.data(), message.data(), message.size(), PREFIX, sizeof(PREFIX),
                                                       randomness.data(), sk.bytes.data(), 0) == 0;
}

bool Verify(std::span<const unsigned char> pubkey, const uint256& message, std::span<const unsigned char> sig)
{
    return pubkey.size() == PUBKEY_SIZE && sig.size() == SIG_SIZE &&
           PQCP_MLDSA_NATIVE_MLDSA87_verify_internal(sig.data(), message.data(), message.size(), PREFIX, sizeof(PREFIX), pubkey.data(), 0) == 0;
}
} // namespace mldsa87
