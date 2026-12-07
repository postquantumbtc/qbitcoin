// Copyright (c) 2026 The Qbitcoin developers
// Distributed under the MIT software license, see the accompanying file COPYING.
#include <consensus/params.h>
#include <validation.h>
#include <boost/test/unit_test.hpp>

BOOST_AUTO_TEST_SUITE(reserve_tests)

BOOST_AUTO_TEST_CASE(issuance_boundaries)
{
    Consensus::Params params{};
    params.nSubsidyHalvingInterval = 210'000;
    params.project_reserve_script = CScript() << OP_2 << std::vector<unsigned char>(32, 1);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(0, params), 0);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(1, params), PROJECT_RESERVE_AMOUNT);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(2, params), 50 * COIN);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(209'999, params), 50 * COIN);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(210'000, params), 25 * COIN);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(924'031, params), 312'500'000);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(924'032, params), 0);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(std::numeric_limits<int>::max(), params), 0);
    CAmount total{0};
    for (int h = 0; h <= 924'032; ++h) total += GetBlockSubsidy(h, params);
    BOOST_CHECK_EQUAL(total, MAX_MONEY);
}

BOOST_AUTO_TEST_SUITE_END()
