#!/usr/bin/env python3
# Copyright (c) 2022-present The Bitcoin Core developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test qbit-chainstate tool functionality

Test basic block processing via qbit-chainstate tool, including detecting
duplicates and malformed input.

Test that qbit-chainstate can load a datadir initialized with an assumeutxo
snapshot and extend the snapshot chain with new blocks.
"""

import subprocess

from test_framework.assumeutxo import FIXTURE_MOCKTIME, FIXTURE_PATH, PAYOUT_ADDRESS, SNAPSHOT_BLOCK, SNAPSHOT_HEIGHT, load_fixture
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

START_HEIGHT = 199


class BitcoinChainstateTest(BitcoinTestFramework):
    def skip_test_if_missing_module(self):
        self.skip_if_no_bitcoin_chainstate()

    def set_test_params(self):
        """Use the pregenerated, deterministic chain up to height 199."""
        self.setup_clean_chain = True
        self.num_nodes = 2
        self.extra_args = [["-conf=bitcoin.conf", f"-mocktime={FIXTURE_MOCKTIME}"] for _ in range(self.num_nodes)]

    def setup_network(self):
        """Start with the nodes disconnected so that one can generate a snapshot
        including blocks the other hasn't yet seen."""
        self.add_nodes(self.num_nodes, self.extra_args)
        # Import a file starting at height one into an empty datadir with index checks enabled.
        self.start_nodes(extra_args=[
            [*self.extra_args[0], f"-loadblock={FIXTURE_PATH}", "-checkblockindex=1"],
            self.extra_args[1],
        ])
        self.wait_until(lambda: self.nodes[0].getblockcount() == SNAPSHOT_HEIGHT)
        load_fixture(self.nodes[1], START_HEIGHT)

    def generate_snapshot_chain(self):
        self.log.info(f"Dump the imported regtest chain at height {SNAPSHOT_HEIGHT}")
        n0 = self.nodes[0]
        n0.setmocktime(n0.getblockheader(n0.getbestblockhash())['time'])
        assert_equal(n0.getblockcount(), SNAPSHOT_HEIGHT)
        assert_equal(n0.getbestblockhash(), SNAPSHOT_BLOCK)
        return n0.dumptxoutset('utxos.dat', "latest")

    def add_block(self, datadir, input, *, expected_stderr=None, expected_stdout=None):
        proc = subprocess.Popen(
            self.get_binaries().chainstate_argv() + ["-regtest", datadir],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        stdout, stderr = proc.communicate(input=input + "\n", timeout=5 * self.options.timeout_factor)
        self.log.debug("STDOUT: {0}".format(stdout.strip("\n")))
        self.log.info("STDERR: {0}".format(stderr.strip("\n")))

        if expected_stderr is not None and expected_stderr not in stderr:
            raise AssertionError(f"Expected stderr output '{expected_stderr}' does not partially match stderr:\n{stderr}")
        if expected_stdout is not None and expected_stdout not in stdout:
            raise AssertionError(f"Expected stdout output '{expected_stdout}' does not partially match stdout:\n{stdout}")

    def basic_test(self):
        n0 = self.nodes[0]
        n1 = self.nodes[1]
        datadir = n1.chain_path
        n1.stop_node()
        block = n0.getblock(n0.getblockhash(START_HEIGHT+1), 0)
        self.log.info(f"Test qbit-chainstate {self.get_binaries().chainstate_argv()} with datadir: {datadir}")
        self.add_block(datadir, block, expected_stderr="Block has not yet been rejected")
        self.add_block(datadir, block, expected_stderr="duplicate")
        self.add_block(datadir, "00", expected_stderr="Block decode failed")
        self.add_block(datadir, "", expected_stderr="Empty line found")

    def assumeutxo_test(self, dump_output_path):
        n0 = self.nodes[0]
        n1 = self.nodes[1]
        self.start_node(1)
        self.log.info("Submit headers for new blocks to node1, then load the snapshot so it activates")
        for height in range(START_HEIGHT+2, SNAPSHOT_HEIGHT+1):
            block = n0.getblock(n0.getblockhash(height), 0)
            n1.submitheader(block)
        assert_equal(n1.getblockcount(), START_HEIGHT+1)
        loaded = n1.loadtxoutset(dump_output_path)
        assert_equal(loaded['base_height'], SNAPSHOT_HEIGHT)
        datadir = n1.chain_path
        n1.stop_node()
        self.log.info(f"Test qbit-chainstate {self.get_binaries().chainstate_argv()} with an assumeutxo datadir: {datadir}")
        new_tip_hash = self.generatetoaddress(n0, 1, PAYOUT_ADDRESS, sync_fun=self.no_op)[0]
        self.add_block(datadir, n0.getblock(new_tip_hash, 0), expected_stdout="Block tip changed")

    def run_test(self):
        dump_output = self.generate_snapshot_chain()
        self.basic_test()
        self.assumeutxo_test(dump_output['path'])

if __name__ == "__main__":
    BitcoinChainstateTest(__file__).main()
