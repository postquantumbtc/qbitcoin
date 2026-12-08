// Distributed under the MIT software license, see the accompanying file COPYING.
#ifndef QBITCOIN_PONW_MATRIX_H
#define QBITCOIN_PONW_MATRIX_H

#include <uint256.h>

namespace ponw {
/** SHA-256 of the row-major signed 32-bit little-endian matrix product. */
uint256 MatrixCommitment(const uint256& seed);
}
#endif
