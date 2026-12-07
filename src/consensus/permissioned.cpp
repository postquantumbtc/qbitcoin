// Copyright (c) 2026 The Qbitcoin developers
// Distributed under the MIT software license, see the accompanying file COPYING.
#include <consensus/permissioned.h>

#include <chain.h>
#include <consensus/consensus.h>
#include <consensus/merkle.h>
#include <consensus/params.h>
#include <hash.h>
#include <pow.h>
#include <primitives/block.h>
#include <streams.h>
#include <util/strencodings.h>

#include <algorithm>
#include <stdexcept>

namespace permissioned {
namespace {
constexpr unsigned char GENESIS_TAG[]{"Qbitcoin/Genesis/v1"};
constexpr std::array<unsigned char, 4> MINER_TAG{'Q','B','M',1};
constexpr std::array<unsigned char, 4> UPDATE_TAG{'Q','B','A',1};
constexpr size_t APPROVAL_SIZE = 1 + mldsa87::SIG_SIZE;
constexpr size_t UPDATE_PREFIX = UPDATE_TAG.size() + 8 + 32 + 1;

bool Approvals(std::span<const unsigned char> data, const Rules& rules, const uint256& message)
{
    if (data.size() != 2 * APPROVAL_SIZE || data[0] >= data[APPROVAL_SIZE]) return false;
    for (size_t offset : {size_t{0}, APPROVAL_SIZE}) {
        const auto index = data[offset];
        if (index >= rules.administrators.size() || !mldsa87::Verify(rules.administrators[index],
                message, data.subspan(offset + 1, mldsa87::SIG_SIZE))) return false;
    }
    return true;
}
} // namespace

void InstallGenesis(Consensus::Params& params, CBlock& block, MessageStartChars& magic,
                    const SealedGenesis& launch, uint8_t network, bool regtest, bool open_mining)
{
    const auto fail = [] { throw std::runtime_error("Invalid or incomplete signed Qbitcoin genesis"); };
    const auto record = ParseHex(launch.record_hex);
    const auto approvals = ParseHex(launch.approvals_hex);
    if (record.size() < sizeof(GENESIS_TAG) ||
        !std::equal(std::begin(GENESIS_TAG), std::end(GENESIS_TAG), record.begin())) fail();
    SpanReader input{MakeByteSpan(record).subspan(sizeof(GENESIS_TAG))};
    uint8_t net, threshold, administrators, miners;
    uint32_t time, bits, halving, spacing, timespan, maturity;
    CAmount allocation, budget, base_reward;
    input >> net >> time >> bits >> magic >> allocation >> budget >> base_reward
          >> halving >> spacing >> timespan >> maturity >> threshold >> administrators;
    if (net != network || (net != 0 && net != 2) || threshold != 2 || administrators != 3 ||
        base_reward != 50 * COIN || halving != 210000 || spacing != 600 || timespan != 14 * 86400 ||
        maturity != COINBASE_MATURITY || allocation != 1'050'000 * COIN ||
        budget != MAX_MONEY - allocation) fail();
    auto rules = std::make_shared<Rules>();
    mldsa87::PubKey miner;
    uint256 reserve;
    for (auto& admin : rules->administrators) input >> admin;
    input >> miners >> miner >> reserve;
    if (!input.empty() || miners != 1 || reserve.IsNull() != (allocation == 0)) fail();
    std::set<uint256> ids;
    for (const auto& admin : rules->administrators) ids.insert(mldsa87::Commitment(admin));
    const auto producer = mldsa87::Commitment(miner);
    if (ids.size() != 3 || ids.contains(producer) || (allocation && (ids.contains(reserve) || reserve == producer))) fail();
    auto registry = std::make_shared<Registry>();
    registry->approval_required = !open_mining;
    registry->revision = mldsa87::Commitment(record);
    registry->miners.insert(producer);
    if (!Approvals(approvals, *rules, registry->revision)) fail();
    rules->initial = registry;
    rules->allocation = allocation;
    if (allocation) rules->reserve_script = CScript() << OP_2 << reserve;

    CMutableTransaction coinbase;
    coinbase.version = 1;
    coinbase.vin.resize(1);
    coinbase.vin[0].scriptSig = CScript() << std::array<unsigned char,4>{'Q','B','G',1}
                                        << int64_t{launch.extra_nonce};
    coinbase.vout.emplace_back(0, CScript() << OP_RETURN << record);
    coinbase.vout.emplace_back(0, CScript() << OP_RETURN << approvals);
    block = CBlock{};
    block.nVersion = 1;
    block.nTime = time;
    block.nBits = bits;
    block.nNonce = launch.nonce;
    block.vtx.push_back(MakeTransactionRef(std::move(coinbase)));
    block.hashMerkleRoot = BlockMerkleRoot(block);
    params.hashGenesisBlock = block.GetHash();
    if (uint256::FromHex(launch.block_hash) != params.hashGenesisBlock ||
        !CheckProofOfWorkImpl(params.hashGenesisBlock, bits, params)) fail();
    params.nSubsidyHalvingInterval = halving;
    params.nPowTargetSpacing = spacing;
    params.nPowTargetTimespan = timespan;
    params.miner_rules = std::move(rules);
    if (!regtest && bits != (net == 0 ? 0x1c1fffe0U : 0x1d00ffffU)) fail();
}

CAmount Subsidy(int height, const Consensus::Params& params)
{
    const CAmount allocation = params.miner_rules->allocation;
    if (height == 0) return 0;
    if (height == 1 && allocation) return allocation;
    CAmount remaining = MAX_MONEY - allocation;
    const int64_t interval = params.nSubsidyHalvingInterval;
    for (int64_t era = 0, reward = 50 * COIN; reward && remaining; ++era, reward >>= 1) {
        const int64_t start = std::max<int64_t>(era * interval, allocation ? 2 : 1);
        const int64_t end = (era + 1) * interval;
        const int64_t preceding = std::max<int64_t>(0, std::min<int64_t>(height, end) - start);
        if (preceding > remaining / reward) return 0;
        remaining -= preceding * reward;
        if (height < end) return std::min(remaining, reward);
    }
    return 0;
}

CScript MinerScript(const uint256& key_id)
{
    std::vector<unsigned char> payload(MINER_TAG.begin(), MINER_TAG.end());
    payload.insert(payload.end(), key_id.begin(), key_id.end());
    return CScript() << OP_RETURN << payload;
}

CScript UpdateScript(std::span<const unsigned char> record)
{
    return CScript() << OP_RETURN << record;
}

uint256 BlockMessage(const uint256& genesis, int height, const uint256& hash)
{
    return (TaggedHash("Qbitcoin/MinerBlock/v1") << genesis << uint32_t(height) << hash).GetSHA256();
}

bool VerifyBlockSignature(const CBlock& block, const Consensus::Params& params, int height)
{
    if (block.vtx.empty() || block.vtx[0]->vin.size() != 1) return false;
    const auto& wit = block.vtx[0]->vin[0].scriptWitness;
    if (wit.size() != 3 || wit[0].size() != 32 || wit[1].size() != mldsa87::PUBKEY_SIZE ||
        wit[2].size() != mldsa87::SIG_SIZE) return false;
    const CScript commitment = MinerScript(mldsa87::Commitment(wit[1]));
    size_t matches{0};
    for (const auto& out : block.vtx[0]->vout) {
        const auto& script = out.scriptPubKey;
        if (script.size() != commitment.size() || script[0] != OP_RETURN || script[1] != 36 ||
            !std::equal(MINER_TAG.begin(), MINER_TAG.end(), script.begin()+2)) continue;
        if (out.nValue || script != commitment || ++matches != 1) return false;
    }
    return matches == 1 && mldsa87::Verify(wit[1], BlockMessage(params.hashGenesisBlock, height, block.GetHash()), wit[2]);
}

const std::shared_ptr<const Registry>& ParentRegistry(const CBlockIndex& parent, const Rules& rules)
{
    AssertLockHeld(cs_main);
    if (parent.nHeight == 0) return rules.initial;
    return parent.miner_registry;
}

std::string CheckTransition(const CBlock& block, const Consensus::Params& params, int height,
                            const std::shared_ptr<const Registry>& parent, std::shared_ptr<const Registry>& next)
{
    const Rules& rules = *params.miner_rules;
    const auto& cb = *block.vtx[0];
    const auto& wit = cb.vin[0].scriptWitness;
    if (!parent || wit.size() != 3 || (parent->approval_required && !parent->miners.contains(mldsa87::Commitment(wit[1])))) return "bad-miner-unauthorized";
    next = parent;
    size_t reserve_outputs{0};
    for (const auto& out : cb.vout) {
        const auto& script = out.scriptPubKey;
        if (height == 1 && rules.allocation) {
            if (script == rules.reserve_script && out.nValue == rules.allocation) ++reserve_outputs;
            else if (out.nValue || !script.IsUnspendable()) return "bad-reserve-allocation";
        }
        // The governance record is one canonical PUSHDATA2 after OP_RETURN.
        if (script.size() < 8 || script[0] != OP_RETURN || script[1] != OP_PUSHDATA2 ||
            !std::equal(UPDATE_TAG.begin(), UPDATE_TAG.end(), script.begin()+4)) continue;
        const auto data = std::span{script}.subspan(4);
        if (out.nValue || next != parent || data.size() < UPDATE_PREFIX || ReadLE16(script.data()+2) != data.size()) return "bad-miner-update";
        const unsigned char op = data[44]; // Revoke, grant, open mining, require approval.
        const size_t statement_size = UPDATE_PREFIX + (op <= 1 ? mldsa87::PUBKEY_SIZE : 0);
        if (op > 3 || data.size() != statement_size + 2 * APPROVAL_SIZE) return "bad-miner-update";
        const auto statement = data.first(statement_size);
        HashWriter writer = TaggedHash("Qbitcoin/MinerRegistry/v1");
        writer << params.hashGenesisBlock;
        writer.write(std::as_bytes(statement));
        const auto digest = writer.GetSHA256();
        const uint64_t seq = ReadLE64(data.data()+4);
        const uint256 previous{data.subspan(12,32)};
        if (seq != parent->sequence + 1 || previous != parent->revision ||
            !Approvals(data.last(2 * APPROVAL_SIZE), rules, digest)) return "bad-miner-update";
        auto changed = std::make_shared<Registry>(*parent);
        changed->sequence = seq;
        changed->revision = digest;
        if (op <= 1) {
            const auto key = mldsa87::Commitment(data.subspan(UPDATE_PREFIX, mldsa87::PUBKEY_SIZE));
            if (parent->miners.contains(key) == (op == 1)) return "bad-miner-update";
            if (op == 1) changed->miners.insert(key);
            else changed->miners.erase(key);
        } else {
            changed->approval_required = op == 3;
            if (changed->approval_required == parent->approval_required) return "bad-miner-update";
        }
        if (changed->approval_required && changed->miners.empty()) return "bad-miner-update";
        next = std::move(changed);
    }
    if (height == 1 && rules.allocation && (reserve_outputs != 1 || block.vtx.size() != 1)) return "bad-reserve-allocation";
    return {};
}
} // namespace permissioned
