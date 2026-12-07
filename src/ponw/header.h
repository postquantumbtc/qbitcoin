// Distributed under the MIT software license, see the accompanying file COPYING.
#ifndef QBITCOIN_PONW_HEADER_H
#define QBITCOIN_PONW_HEADER_H

#include <serialize.h>
#include <uint256.h>

#include <memory>
#include <vector>

namespace ponw {
// An overflowing compact target cannot occur in any valid historical header.
inline constexpr uint32_t WIRE_MARKER{0xff504e57};
inline constexpr size_t MAX_PROOF_BYTES{384 * 1024};
inline constexpr size_t MAX_HEADER_EXTENSION{4 + 32 + 5 + MAX_PROOF_BYTES};

struct Proof {
    uint256 product;
    std::vector<unsigned char> seal;
};
using ProofRef = std::shared_ptr<const Proof>;

// Network and disk indexes use the same encoding. The 80-byte block ID preimage
// always uses the actual target, and excludes the replaceable proof witness.
template<typename Stream, typename Header>
void WriteWork(Stream& s, const Header& h)
{
    if (h.ponw_proof) ::Serialize(s, WIRE_MARKER);
    ::Serialize(s, h.nBits);
    ::Serialize(s, h.nNonce);
    if (h.ponw_proof) {
        ::Serialize(s, h.ponw_proof->product);
        ::Serialize(s, h.ponw_proof->seal);
    }
}

template<typename Stream, typename Header>
void ReadWork(Stream& s, Header& h)
{
    ::Unserialize(s, h.nBits);
    const bool extended{h.nBits == WIRE_MARKER};
    if (extended) ::Unserialize(s, h.nBits);
    ::Unserialize(s, h.nNonce);
    h.ponw_proof.reset();
    if (!extended) return;
    auto proof{std::make_shared<Proof>()};
    ::Unserialize(s, proof->product);
    const auto size{ReadCompactSize(s)};
    if (size == 0 || size > MAX_PROOF_BYTES) throw std::ios_base::failure("Invalid PoNW proof size");
    proof->seal.resize(size);
    s.read(MakeWritableByteSpan(proof->seal));
    h.ponw_proof = std::move(proof);
}
} // namespace ponw
#endif
