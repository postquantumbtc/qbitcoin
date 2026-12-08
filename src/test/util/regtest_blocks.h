// Copyright (c) 2026 The Qbitcoin developers
// Distributed under the MIT software license, see the accompanying file COPYING.

#ifndef BITCOIN_TEST_UTIL_REGTEST_BLOCKS_H
#define BITCOIN_TEST_UTIL_REGTEST_BLOCKS_H

#include <crypto/common.h>
#include <test/util/data/regtest_blocks.raw.h>

#include <span>
#include <stdexcept>
#include <vector>

namespace test {
// The shared regtest fixture uses blk*.dat framing without disk obfuscation.
inline const std::vector<std::span<const std::byte>>& RegtestBlocks()
{
    static const auto blocks = [] {
        std::vector<std::span<const std::byte>> result;
        std::span<const std::byte> data{test::data::regtest_blocks};
        while (!data.empty()) {
            if (data.size() < 8 || ReadLE32(data.data()) != 0x8f5d7658U) {
                throw std::runtime_error("Invalid regtest fixture record header");
            }
            const auto size{ReadLE32(data.data() + 4)};
            data = data.subspan(8);
            if (size == 0 || size > data.size()) throw std::runtime_error("Invalid regtest fixture block size");
            result.push_back(data.first(size));
            data = data.subspan(size);
        }
        if (result.size() != 299) throw std::runtime_error("Incomplete regtest fixture");
        return result;
    }();
    return blocks;
}
} // namespace test

#endif // BITCOIN_TEST_UTIL_REGTEST_BLOCKS_H
