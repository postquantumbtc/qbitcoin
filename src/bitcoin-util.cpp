// Copyright (c) 2009-present The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <bitcoin-build-config.h>

#include <arith_uint256.h>
#include <chain.h>
#include <chainparams.h>
#include <chainparamsbase.h>
#include <clientversion.h>
#include <common/args.h>
#include <common/license_info.h>
#include <common/system.h>
#include <compat/compat.h>
#include <consensus/merkle.h>
#include <consensus/validation.h>
#include <core_io.h>
#include <crypto/sha256.h>
#include <hash.h>
#include <random.h>
#include <streams.h>
#include <univalue.h>
#include <util/check.h>
#include <util/exception.h>
#include <util/strencodings.h>
#include <util/translation.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <cstdio>
#include <functional>
#include <iostream>
#include <iterator>
#include <memory>
#include <thread>

static const int CONTINUE_EXECUTION=-1;

const TranslateFn G_TRANSLATION_FUN{nullptr};

static void SetupBitcoinUtilArgs(ArgsManager &argsman)
{
    SetupHelpOptions(argsman);

    argsman.AddArg("-version", "Print version and exit", ArgsManager::ALLOW_ANY, OptionsCategory::OPTIONS);

    argsman.AddCommand("grind", "Perform proof of work on hex header string");
    argsman.AddCommand("grindblock", "Read a getblocktemplate JSON object from stdin and mine a block for the supplied payout script");
    argsman.AddCommand("prepareponwblock", "Build a PoNW block candidate from a mining template on stdin");
    argsman.AddCommand("sealblock", "Attach a producer signature to a solved block read from stdin");
    argsman.AddCommand("getchainparams", "Get hardcoded parameters for the selected chain");

    SetupChainParamsBaseOptions(argsman);
}

// This function returns either one of EXIT_ codes when it's expected to stop the process or
// CONTINUE_EXECUTION when it's expected to continue further.
static int AppInitUtil(ArgsManager& args, int argc, char* argv[])
{
    SetupBitcoinUtilArgs(args);
    std::string error;
    if (!args.ParseParameters(argc, argv, error)) {
        tfm::format(std::cerr, "Error parsing command line arguments: %s\n", error);
        return EXIT_FAILURE;
    }

    if (HelpRequested(args) || args.GetBoolArg("-version", false)) {
        // First part of help message is specific to this utility
        std::string strUsage = CLIENT_NAME " qbit-util utility version " + FormatFullVersion() + "\n";

        if (args.GetBoolArg("-version", false)) {
            strUsage += FormatParagraph(LicenseInfo());
        } else {
            strUsage += "\n"
                "The qbit-util tool provides bitcoin related functionality that does not rely on the ability to access a running node. Available [commands] are listed below.\n"
                "\n"
                "Usage:  qbit-util [options] [command]\n"
                "or:     qbit-util [options] grind <hex-block-header>\n"
                "or:     qbit-util grindblock <hex-payout-script>\n";
            strUsage += "\n" + args.GetHelpMessage();
        }

        tfm::format(std::cout, "%s", strUsage);

        if (argc < 2) {
            tfm::format(std::cerr, "Error: too few parameters\n");
            return EXIT_FAILURE;
        }
        return EXIT_SUCCESS;
    }

    // Check for chain settings (Params() calls are only valid after this clause)
    try {
        const auto chain = args.GetChainType();
        if (const auto command = args.GetCommand(); command && command->command == "getchainparams") SelectParams(chain);
    } catch (const std::exception& e) {
        tfm::format(std::cerr, "Error: %s\n", e.what());
        return EXIT_FAILURE;
    }

    return CONTINUE_EXECUTION;
}

static void grind_task(uint32_t nBits, CBlockHeader header, uint32_t offset, uint32_t step, std::atomic<bool>& found, uint32_t& proposed_nonce)
{
    arith_uint256 target;
    bool neg, over;
    target.SetCompact(nBits, &neg, &over);
    if (target == 0 || neg || over) return;
    header.nNonce = offset;

    uint32_t finish = std::numeric_limits<uint32_t>::max() - step;
    finish = finish - (finish % step) + offset;

    while (!found && header.nNonce < finish) {
        const uint32_t next = (finish - header.nNonce < 5000*step) ? finish : header.nNonce + 5000*step;
        do {
            if (UintToArith256(header.GetHash()) <= target) {
                if (!found.exchange(true)) {
                    proposed_nonce = header.nNonce;
                }
                return;
            }
            header.nNonce += step;
        } while(header.nNonce != next);
    }
}

static bool GrindHeader(CBlockHeader& header)
{
    uint32_t nBits = header.nBits;
    std::atomic<bool> found{false};
    uint32_t proposed_nonce{};

    std::vector<std::thread> threads;
    int n_tasks = std::max(1u, std::thread::hardware_concurrency());
    threads.reserve(n_tasks);
    for (int i = 0; i < n_tasks; ++i) {
        threads.emplace_back(grind_task, nBits, header, i, n_tasks, std::ref(found), std::ref(proposed_nonce));
    }
    for (auto& t : threads) {
        t.join();
    }
    if (found) {
        header.nNonce = proposed_nonce;
    }
    return found;
}

static int Grind(const std::vector<std::string>& args, std::string& strPrint)
{
    if (args.size() != 1) {
        strPrint = "Must specify block header to grind";
        return EXIT_FAILURE;
    }
    CBlockHeader header;
    if (!DecodeHexBlockHeader(header, args[0])) {
        strPrint = "Could not decode block header";
        return EXIT_FAILURE;
    }
    if (header.ponw_proof) {
        strPrint = "Use qbit mine for a PoNW block";
        return EXIT_FAILURE;
    }
    if (!GrindHeader(header)) {
        strPrint = "Could not satisfy difficulty target";
        return EXIT_FAILURE;
    }

    DataStream ss{};
    ss << header;
    strPrint = HexStr(ss);
    return EXIT_SUCCESS;
}

static CBlock BlockFromTemplate(const UniValue& tmpl, const CScript& payout)
{
    bool permissioned_pow{false};
    for (const auto& rule : tmpl["rules"].get_array().getValues()) {
        if (rule.get_str() == "!permissionedpow" || rule.get_str() == "!signedpow") {
            permissioned_pow = true;
            continue;
        }
        if (rule.get_str().starts_with("!") && rule.get_str() != "!segwit" && rule.get_str() != "!ponw-v1") {
            throw std::runtime_error("Unsupported mandatory template rule: " + rule.get_str());
        }
    }
    CBlock block;
    const auto previous{uint256::FromHex(tmpl["previousblockhash"].get_str())};
    const auto bits{ToIntegral<uint32_t>(tmpl["bits"].get_str(), 16)};
    const auto target{uint256::FromHex(tmpl["target"].get_str())};
    bool negative{}, overflow{};
    if (!previous || !bits || !target || target->IsNull() ||
        arith_uint256{}.SetCompact(*bits, &negative, &overflow) != UintToArith256(*target) || negative || overflow) {
        throw std::runtime_error("Invalid block template header or difficulty target");
    }
    block.hashPrevBlock = *previous;
    block.nBits = *bits;
    block.nVersion = tmpl["version"].getInt<int32_t>();
    block.nTime = tmpl["curtime"].getInt<uint32_t>();

    const auto height{tmpl["height"].getInt<int32_t>()};
    const auto reward{tmpl["coinbasevalue"].getInt<CAmount>()};
    if (height < 1 || !MoneyRange(reward)) throw std::runtime_error("Invalid coinbase height or amount");
    CMutableTransaction coinbase;
    coinbase.nLockTime = height - 1;
    auto& input{coinbase.vin.emplace_back()};
    input.nSequence = CTxIn::MAX_SEQUENCE_NONFINAL;
    input.scriptSig << height;
    for (const auto& aux : tmpl["coinbaseaux"].get_obj().getValues()) {
        const auto bytes{TryParseHex<unsigned char>(aux.get_str())};
        if (!bytes) throw std::runtime_error("Invalid coinbase auxiliary data");
        input.scriptSig.insert(input.scriptSig.end(), bytes->begin(), bytes->end());
    }
    std::array<unsigned char, 16> extra_nonce;
    GetRandBytes(extra_nonce);
    input.scriptSig << extra_nonce;
    if (input.scriptSig.size() > 100) throw std::runtime_error("Coinbase script exceeds the consensus limit");
    if (tmpl.exists("reserve_script") && tmpl["reserve_script"].get_str() != HexStr(payout)) {
        throw std::runtime_error("The first mainnet block must pay the project reserve");
    }
    coinbase.vout.emplace_back(reward, payout);

    block.vtx.emplace_back(); // Reserve the coinbase position for the witness merkle tree.
    for (const auto& entry : tmpl["transactions"].get_array().getValues()) {
        CMutableTransaction tx;
        if (!DecodeHexTx(tx, entry["data"].get_str())) throw std::runtime_error("Invalid template transaction");
        block.vtx.push_back(MakeTransactionRef(std::move(tx)));
    }
    if (tmpl.exists("default_witness_commitment")) {
        const auto script{ParseHex(tmpl["default_witness_commitment"].get_str())};
        coinbase.vout.emplace_back(0, CScript(script.begin(), script.end()));
        input.scriptWitness = CScriptWitness{{std::vector<unsigned char>(32, 0)}};
    }
    if (permissioned_pow) {
        const auto pub = ParseHex(tmpl["producer_public_key"].get_str());
        if (pub.size() != mldsa87::PUBKEY_SIZE || !tmpl.exists("default_witness_commitment")) {
            throw std::runtime_error("A producer key and witness commitment are required");
        }
        coinbase.vout.emplace_back(0, permissioned::MinerScript(mldsa87::Commitment(pub)));
        if (tmpl.exists("registry_update")) {
            coinbase.vout.emplace_back(0, permissioned::UpdateScript(ParseHex(tmpl["registry_update"].get_str())));
        }
        input.scriptWitness = CScriptWitness{{std::vector<unsigned char>(32), pub, std::vector<unsigned char>(mldsa87::SIG_SIZE)}};
    }
    block.vtx.front() = MakeTransactionRef(std::move(coinbase));
    if (tmpl.exists("default_witness_commitment")) {
        const uint256 expected{(HashWriter{} << BlockWitnessMerkleRoot(block) << uint256::ZERO).GetHash()};
        const CScript& script{block.vtx.front()->vout[1].scriptPubKey};
        if (GetWitnessCommitmentIndex(block) != 1 || !std::equal(expected.begin(), expected.end(), script.begin() + 6)) {
            throw std::runtime_error("Template transactions do not match the witness commitment");
        }
    }
    block.hashMerkleRoot = BlockMerkleRoot(block);
    return block;
}

static int GrindBlock(const std::vector<std::string>& args, std::string& strPrint, bool prepare_ponw = false)
{
    if (args.size() != 1) throw std::runtime_error("Specify one ML-DSA-87 payout script");
    const auto bytes{ParseHex(args[0])};
    const CScript payout(bytes.begin(), bytes.end());
    if (!payout.IsPayToMLDSA87()) throw std::runtime_error("Invalid ML-DSA-87 payout script");
    const std::string json{std::istreambuf_iterator<char>{std::cin}, {}};
    UniValue tmpl;
    if (!tmpl.read(json)) throw std::runtime_error("Expected getblocktemplate JSON on stdin");
    CBlock block{BlockFromTemplate(tmpl, payout)};
    const auto& rules{tmpl["rules"].get_array().getValues()};
    const bool ponw{std::ranges::any_of(rules, [](const auto& rule) { return rule.get_str() == "!ponw-v1"; })};
    if (ponw != prepare_ponw) throw std::runtime_error("Use prepareponwblock for PoNW templates and grindblock for SHA-256d templates");
    if (!ponw && !GrindHeader(block)) {
        strPrint = "Could not satisfy difficulty target";
        return EXIT_FAILURE;
    }
    DataStream data;
    data << TX_WITH_WITNESS(block);
    strPrint = HexStr(data);
    return EXIT_SUCCESS;
}

static int SealBlock(const std::vector<std::string>& args, std::string& output)
{
    if (!args.empty()) throw std::runtime_error("sealblock takes a JSON object on stdin");
    const std::string input{std::istreambuf_iterator<char>{std::cin}, {}};
    UniValue request;
    CBlock block;
    if (!request.read(input) || !DecodeHexBlk(block, request["block"].get_str()) ||
        block.vtx.empty() || !block.vtx[0]->IsCoinBase()) throw std::runtime_error("Invalid solved block");
    CMutableTransaction cb{*block.vtx[0]};
    const auto& witness = cb.vin[0].scriptWitness;
    if (witness.size() != 3) throw std::runtime_error("Missing producer witness");
    const auto sig = ParseHex(request["signature"].get_str());
    const auto genesis = uint256::FromHex(request["genesis"].get_str());
    if (!genesis) throw std::runtime_error("Invalid genesis hash");
    cb.vin[0].scriptWitness = CScriptWitness{{{witness[0].begin(), witness[0].end()},
                                            {witness[1].begin(), witness[1].end()}, sig}};
    block.vtx[0] = MakeTransactionRef(std::move(cb));
    Consensus::Params check{};
    check.hashGenesisBlock = *genesis;
    if (!permissioned::VerifyBlockSignature(block, check, request["height"].getInt<int>())) {
        throw std::runtime_error("Invalid producer signature for this solved block");
    }
    DataStream data;
    data << TX_WITH_WITNESS(block);
    output = HexStr(data);
    return EXIT_SUCCESS;
}

static int GetChainParams(const std::vector<std::string>& args, std::string& strPrint)
{
    if (!args.empty()) {
        strPrint = "getchainparams does not take arguments";
        return EXIT_FAILURE;
    }

    const auto& params = Params();
    const auto& consensus = params.GetConsensus();

    UniValue result{UniValue::VOBJ};
    result.pushKV("chain", params.GetChainTypeString());
    result.pushKV("test_chain", params.IsTestChain());
    result.pushKV("genesis", consensus.hashGenesisBlock.GetHex());
    result.pushKV("subsidy_halving_interval", consensus.nSubsidyHalvingInterval);

    if (consensus.signet_blocks) {
        UniValue signet{UniValue::VOBJ};
        signet.pushKV("challenge", HexStr(consensus.signet_challenge));
        result.pushKV("signet", signet);
    }

    {
        UniValue pow{UniValue::VOBJ};
        pow.pushKV("limit", consensus.powLimit.ToString());
        if (!consensus.fPowNoRetargeting) {
            pow.pushKV("target_spacing", TicksSeconds(consensus.PowTargetSpacing()));
            pow.pushKV("difficulty_retarget_interval", consensus.DifficultyAdjustmentInterval());
            std::string mindiff_blocks = (consensus.fPowAllowMinDifficultyBlocks ?
                  (consensus.enforce_BIP94 ? "bip94" : "yes") : "no");
            pow.pushKV("mindiff_blocks", mindiff_blocks);
        }
        result.pushKV("pow", pow);
    }

    {
        UniValue net{UniValue::VOBJ};
        net.pushKV("default_port", params.GetDefaultPort());
        net.pushKV("magic", HexStr(params.MessageStart()));
        UniValue dns{UniValue::VARR};
        for (const auto& seed : params.DNSSeeds()) {
            dns.push_back(seed);
        }
        net.pushKV("dns_seeds", dns);
        result.pushKV("net", net);
    }

    {
        UniValue addr{UniValue::VOBJ};
        addr.pushKV("bech32_hrp", params.Bech32HRP());
        result.pushKV("addresses", addr);
    }

    strPrint = result.write(/*prettyIndent=*/2);
    return EXIT_SUCCESS;
}

MAIN_FUNCTION
{
    ArgsManager& args = gArgs;
    SetupEnvironment();
    SHA256AutoDetect();

    try {
        int ret = AppInitUtil(args, argc, argv);
        if (ret != CONTINUE_EXECUTION) {
            return ret;
        }
    } catch (const std::exception& e) {
        PrintExceptionContinue(&e, "AppInitUtil()");
        return EXIT_FAILURE;
    } catch (...) {
        PrintExceptionContinue(nullptr, "AppInitUtil()");
        return EXIT_FAILURE;
    }

    const auto cmd = args.GetCommand();
    if (!cmd) {
        tfm::format(std::cerr, "Error: must specify a command\n");
        return EXIT_FAILURE;
    }

    int ret = EXIT_FAILURE;
    std::string strPrint;
    try {
        if (cmd->command == "grind") {
            ret = Grind(cmd->args, strPrint);
        } else if (cmd->command == "grindblock") {
            ret = GrindBlock(cmd->args, strPrint);
        } else if (cmd->command == "prepareponwblock") {
            ret = GrindBlock(cmd->args, strPrint, true);
        } else if (cmd->command == "sealblock") {
            ret = SealBlock(cmd->args, strPrint);
        } else if (cmd->command == "getchainparams") {
            ret = GetChainParams(cmd->args, strPrint);
        } else {
            AssertUnreachable(); // unknown command should be caught earlier
        }
    } catch (const std::exception& e) {
        strPrint = std::string("error: ") + e.what();
    } catch (...) {
        strPrint = "unknown error";
    }

    if (strPrint != "") {
        tfm::format(ret == 0 ? std::cout : std::cerr, "%s\n", strPrint);
    }

    return ret;
}
