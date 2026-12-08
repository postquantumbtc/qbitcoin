// Distributed under the MIT software license, see the accompanying file COPYING.
#ifndef QBITCOIN_PONW_HEADER_H
#define QBITCOIN_PONW_HEADER_H

#include <serialize.h>
#include <uint256.h>

#include <memory>

namespace ponw {
// The marker overflows the compact target encoding and cannot be a valid nBits.
inline constexpr uint32_t WIRE_MARKER{0xff324e50};
inline constexpr size_t HEADER_EXTENSION{4 + 32};
using ProductRef = std::shared_ptr<const uint256>;

// Network messages and the disk index carry the same fixed-size commitment.
// The canonical 80-byte block ID is also the input to the matrix puzzle.
template<typename Stream, typename Header>
void WriteWork(Stream& s, const Header& h)
{
    if (h.ponw_product) ::Serialize(s, WIRE_MARKER);
    ::Serialize(s, h.nBits);
    ::Serialize(s, h.nNonce);
    if (h.ponw_product) ::Serialize(s, *h.ponw_product);
}

template<typename Stream, typename Header>
void ReadWork(Stream& s, Header& h)
{
    ::Unserialize(s, h.nBits);
    const bool extended{h.nBits == WIRE_MARKER};
    if (extended) ::Unserialize(s, h.nBits);
    ::Unserialize(s, h.nNonce);
    h.ponw_product.reset();
    if (extended) {
        auto product{std::make_shared<uint256>()};
        ::Unserialize(s, *product);
        h.ponw_product = std::move(product);
    }
}
} // namespace ponw
#endif
