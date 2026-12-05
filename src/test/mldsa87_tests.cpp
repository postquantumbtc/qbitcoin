// Copyright (c) 2026 The Qbitcoin developers
// Distributed under the MIT software license, see the accompanying file COPYING.

#include <crypto/hex_base.h>
#include <crypto/mldsa87.h>
#include <kernel/chainparams.h>
#include <pow.h>
#include <primitives/transaction.h>
#include <script/interpreter.h>

#include <boost/test/unit_test.hpp>

#include <array>
#include <numeric>
#include <set>

BOOST_AUTO_TEST_SUITE(mldsa87_tests)

BOOST_AUTO_TEST_CASE(fips204_interoperability)
{
    // Pure ML-DSA-87, empty context, 32 zero message bytes and deterministic signing.
    // Expected SHA-256 digests were independently computed with OpenSSL 3.6.5.
    std::array<unsigned char, 32> seed;
    std::iota(seed.begin(), seed.end(), 0);
    const std::array<unsigned char, 32> randomness{};
    mldsa87::PubKey pk, derived;
    mldsa87::Signature sig;
    const uint256 message;
    BOOST_REQUIRE(mldsa87::PublicKey(seed, derived));
    BOOST_REQUIRE(mldsa87::Sign(seed, message, randomness, pk, sig));
    BOOST_CHECK(derived == pk);
    BOOST_CHECK_EQUAL(HexStr(mldsa87::Commitment(pk)), "91dc389cfaa01470b7f66eee45a4ae9026d154817c754dfe22298b3fa241ffcd");
    BOOST_CHECK_EQUAL(HexStr(mldsa87::Commitment(sig)), "66f5acff51da6d20ee62ebdabc6906f9b6896fb2744709f5843fac49beecb5ce");
    BOOST_CHECK(mldsa87::Verify(pk, message, sig));
    BOOST_CHECK(!mldsa87::Verify(pk, uint256::ONE, sig));
    BOOST_CHECK(!mldsa87::Verify(pk, message, std::span{sig}.first(sig.size() - 1)));
    BOOST_CHECK(!mldsa87::Verify(std::span{pk}.first(pk.size() - 1), message, sig));
    sig.back() ^= 1;
    BOOST_CHECK(!mldsa87::Verify(pk, message, sig));
}

BOOST_AUTO_TEST_CASE(transaction_digest)
{
    const auto script = [](unsigned char key_hash_byte) {
        return CScript{} << OP_2 << std::vector<unsigned char>(32, key_hash_byte);
    };
    CMutableTransaction tx;
    tx.version = 2;
    tx.nLockTime = 33;
    tx.vin.emplace_back(COutPoint{Txid::FromUint256(uint256::ONE), 2}, CScript{}, 11);
    uint256 second;
    second.begin()[0] = 2;
    tx.vin.emplace_back(COutPoint{Txid::FromUint256(second), 3}, CScript{}, 12);
    tx.vout.emplace_back(9000, script(3));
    PrecomputedTransactionData cache;
    cache.Init(tx, {CTxOut{4000, script(1)}, CTxOut{6000, script(2)}}, true);

    // TaggedHash applied to the independent Python test framework's TaprootSignatureHash.
    uint256 hash;
    BOOST_REQUIRE(SignatureHashMLDSA87(hash, tx, 0, SIGHASH_DEFAULT, cache));
    BOOST_CHECK_EQUAL(HexStr(hash), "a4dca5f76729eec4668c83b5bcb83536d3898b722dd266397a34bb8fe17c23bd");
    BOOST_REQUIRE(SignatureHashMLDSA87(hash, tx, 1, SIGHASH_ALL, cache));
    BOOST_CHECK_EQUAL(HexStr(hash), "f3c268f63b0fb66c3160ae92fce32a1a7b0b39a7e2791f09e0c970fe806aa828");
    BOOST_REQUIRE(SignatureHashMLDSA87(hash, tx, 1, SIGHASH_NONE | SIGHASH_ANYONECANPAY, cache));
    BOOST_CHECK_EQUAL(HexStr(hash), "8a2084d98d2b32b6f56f2d2ad4b5d74737efdda510a04e1469bd56801daa1720");
    BOOST_CHECK(!SignatureHashMLDSA87(hash, tx, 1, SIGHASH_SINGLE, cache));
    BOOST_CHECK(!SignatureHashMLDSA87(hash, tx, 0, 4, cache));
    BOOST_CHECK(!SignatureHashMLDSA87(hash, tx, 0, SIGHASH_DEFAULT, PrecomputedTransactionData{}));
}

BOOST_AUTO_TEST_CASE(genesis_networks)
{
    std::set<uint256> hashes;
    std::set<MessageStartChars> magic;
    std::set<std::string> hrps;
    for (const auto& params : std::array{CChainParams::Main(), CChainParams::TestNet(), CChainParams::TestNet4(), CChainParams::SigNet(), CChainParams::RegTest()}) {
        const auto& block = params->GenesisBlock();
        BOOST_CHECK(CheckProofOfWork(block.GetHash(), block.nBits, params->GetConsensus()));
        BOOST_CHECK(block.vtx.front()->vout.front().scriptPubKey.IsUnspendable());
        BOOST_CHECK(params->GetConsensus().defaultAssumeValid.IsNull());
        BOOST_CHECK(params->DNSSeeds().empty());
        BOOST_CHECK(params->FixedSeeds().empty());
        BOOST_CHECK(hashes.insert(block.GetHash()).second);
        BOOST_CHECK(magic.insert(params->MessageStart()).second);
        BOOST_CHECK(hrps.insert(params->Bech32HRP()).second);
    }
}

BOOST_AUTO_TEST_SUITE_END()
