// Copyright (c) 2026 The Qbitcoin developers
// Distributed under the MIT software license, see the accompanying file COPYING.
#ifndef BITCOIN_CONSENSUS_PERMISSIONED_H
#define BITCOIN_CONSENSUS_PERMISSIONED_H

#include <consensus/amount.h>
#include <crypto/mldsa87.h>
#include <kernel/messagestartchars.h>
#include <kernel/cs_main.h>
#include <script/script.h>
#include <serialize.h>
#include <uint256.h>

#include <array>
#include <memory>
#include <set>
#include <span>
#include <string>
#include <string_view>

class CBlock;
class CBlockIndex;
namespace Consensus { struct Params; }

namespace permissioned {
struct Registry {
    uint64_t sequence{0};
    uint256 revision;
    std::set<uint256> miners;
    bool approval_required{true};
    Registry() = default;
    template<class Stream> Registry(deserialize_type, Stream& s) { s >> *this; }
    SERIALIZE_METHODS(Registry, obj)
    {
        // At most one update per block. The high bit is unused by historical sequences.
        constexpr uint64_t OPEN{uint64_t{1} << 63};
        uint64_t encoded{0};
        SER_WRITE(obj, encoded = obj.sequence | (obj.approval_required ? 0 : OPEN));
        READWRITE(encoded, obj.revision, obj.miners);
        SER_READ(obj, obj.sequence = encoded & ~OPEN; obj.approval_required = !(encoded & OPEN));
    }
};

struct Rules {
    std::array<mldsa87::PubKey, 3> administrators;
    std::shared_ptr<const Registry> initial;
    CAmount allocation{0};
    CScript reserve_script;
};

struct SealedGenesis {
    std::string_view record_hex, approvals_hex, block_hash;
    uint32_t extra_nonce, nonce;
};
void InstallGenesis(Consensus::Params& params, CBlock& block, MessageStartChars& magic,
                    const SealedGenesis& launch, uint8_t network, bool regtest = false, bool open_mining = false);
CAmount Subsidy(int height, const Consensus::Params& params);
CScript MinerScript(const uint256& key_id);
CScript UpdateScript(std::span<const unsigned char> record);
uint256 BlockMessage(const uint256& genesis, int height, const uint256& hash);
bool VerifyBlockSignature(const CBlock& block, const Consensus::Params& params, int height);
const std::shared_ptr<const Registry>& ParentRegistry(const CBlockIndex& parent, const Rules& rules) EXCLUSIVE_LOCKS_REQUIRED(cs_main);
std::string CheckTransition(const CBlock& block, const Consensus::Params& params, int height,
                            const std::shared_ptr<const Registry>& parent, std::shared_ptr<const Registry>& next);
} // namespace permissioned
#endif
