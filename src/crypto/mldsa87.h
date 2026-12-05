// Copyright (c) 2026 The Qbitcoin developers
// Distributed under the MIT software license, see the accompanying file COPYING.

#ifndef BITCOIN_CRYPTO_MLDSA87_H
#define BITCOIN_CRYPTO_MLDSA87_H

#include <uint256.h>

#include <array>
#include <cstddef>
#include <span>

namespace mldsa87 {
inline constexpr size_t SEED_SIZE = 32;
inline constexpr size_t PUBKEY_SIZE = 2592;
inline constexpr size_t SIG_SIZE = 4627;
// Stack count, two CompactSize lengths and an optional signature hash type.
inline constexpr size_t MAX_WITNESS_SIZE = 1 + 3 + SIG_SIZE + 1 + 3 + PUBKEY_SIZE;
using PubKey = std::array<unsigned char, PUBKEY_SIZE>;
using Signature = std::array<unsigned char, SIG_SIZE>;

uint256 Commitment(std::span<const unsigned char> bytes);
bool PublicKey(std::span<const unsigned char> seed, PubKey& pubkey);
bool Sign(std::span<const unsigned char> seed, const uint256& message,
          std::span<const unsigned char, 32> randomness, PubKey& pubkey, Signature& sig);
bool Verify(std::span<const unsigned char> pubkey, const uint256& message, std::span<const unsigned char> sig);
} // namespace mldsa87

#endif // BITCOIN_CRYPTO_MLDSA87_H
