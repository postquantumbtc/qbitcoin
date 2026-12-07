// Distributed under the MIT software license, see the accompanying file COPYING.
#ifndef QBITCOIN_PONW_VERIFY_H
#define QBITCOIN_PONW_VERIFY_H

#include <ponw/header.h>

namespace ponw {
extern "C" bool qbit_ponw_verify(const unsigned char*, const unsigned char*, const unsigned char*, size_t);
inline bool Verify(const uint256& seed, const Proof& proof)
{
    return !proof.seal.empty() && proof.seal.size() <= MAX_PROOF_BYTES &&
        qbit_ponw_verify(seed.data(), proof.product.data(), proof.seal.data(), proof.seal.size());
}
}
#endif
