// Distributed under the MIT software license, see the accompanying file COPYING.
#include <ponw/matrix.h>

#include <crypto/common.h>
#include <crypto/sha256.h>

#include <algorithm>
#include <array>
#include <cstdint>

namespace ponw {
namespace {
constexpr size_t SIDE{64};
using Matrix = std::array<std::array<int16_t, SIDE>, SIDE>;

Matrix Operand(const uint256& seed, uint8_t side)
{
    std::array<unsigned char, 37> input;
    std::copy(seed.begin(), seed.end(), input.begin());
    input[32] = side;
    Matrix matrix;
    for (uint32_t counter = 0; counter < SIDE * SIDE / CSHA256::OUTPUT_SIZE; ++counter) {
        WriteLE32(input.data() + 33, counter);
        std::array<unsigned char, CSHA256::OUTPUT_SIZE> bytes;
        CSHA256{}.Write(input.data(), input.size()).Finalize(bytes.data());
        for (size_t i = 0; i < bytes.size(); ++i) {
            const size_t index{counter * bytes.size() + i};
            matrix[index / SIDE][index % SIDE] = static_cast<int8_t>(bytes[i]);
        }
    }
    return matrix;
}
} // namespace

uint256 MatrixCommitment(const uint256& seed)
{
    const auto left{Operand(seed, 0)};
    const auto right{Operand(seed, 1)};
    CSHA256 hash;
    for (const auto& row : left) {
        // Each dot product is bounded by 64 * 128 * 128.
        std::array<int32_t, SIDE> sums{};
        for (size_t k = 0; k < SIDE; ++k) {
            for (size_t col = 0; col < SIDE; ++col) {
                sums[col] += int32_t{row[k]} * right[k][col];
            }
        }
        std::array<unsigned char, SIDE * 4> encoded;
        for (size_t col = 0; col < SIDE; ++col) WriteLE32(encoded.data() + 4 * col, static_cast<uint32_t>(sums[col]));
        hash.Write(encoded.data(), encoded.size());
    }
    uint256 digest;
    hash.Finalize(digest.data());
    return digest;
}
} // namespace ponw
