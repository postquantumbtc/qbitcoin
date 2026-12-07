"""Local ML-DSA-87 block signing and miner registry requests."""
import getpass
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from genesis import KEY_SIZE, SIG_SIZE, SPKI, inspect, public_key, sha, write_new


REQUEST = b"Qbitcoin/RegistryRequest/v1\x00"
UPDATE = b"QBA\x01"
GBT = '{"rules":["segwit","signedpow","permissionedpow","ponw-v1"]}'
OPERATIONS = ("revoke", "grant", "open", "restricted")


def tagged(tag, data):
    prefix = sha(tag.encode())
    return sha(prefix + prefix + data)


class LocalSigner:
    def __init__(self, private, password_fd=None):
        self.private = private
        with private.open("rb") as src:
            encrypted = b"ENCRYPTED PRIVATE KEY" in src.readline(80)
        if password_fd is not None:
            with os.fdopen(os.dup(password_fd), "rb") as stream:
                self.password = stream.readline()
        elif encrypted:
            self.password = getpass.getpass(f"Passphrase for {private}: ").encode() + b"\n"
        else:
            self.password = b"\n"
        der = subprocess.check_output(["openssl","pkey","-in",private,"-passin","stdin","-pubout","-outform","DER"],
                                      input=self.password)
        if not der.startswith(SPKI) or len(der) != len(SPKI) + KEY_SIZE:
            raise ValueError("Expected an ML-DSA-87 private key")
        self.public = der[len(SPKI):]

    def sign(self, digest):
        with tempfile.TemporaryDirectory() as directory:
            message = Path(directory) / "digest"
            message.write_bytes(digest)
            sig = subprocess.check_output(["openssl","pkeyutl","-sign","-rawin","-inkey",self.private,
                                          "-passin","stdin","-in",message], input=self.password)
        if len(sig) != SIG_SIZE:
            raise ValueError("Unexpected ML-DSA-87 signature length")
        return sig


def parse_request(raw):
    if not raw.startswith(REQUEST) or len(raw) < len(REQUEST) + 32 + 45:
        raise ValueError("Invalid miner registry request")
    chain = raw[len(REQUEST):len(REQUEST)+32]
    body = raw[len(REQUEST)+32:]
    if not body.startswith(UPDATE) or body[44] >= len(OPERATIONS) or len(body) != 45 + (KEY_SIZE if body[44] < 2 else 0):
        raise ValueError("Invalid miner registry operation")
    return chain, body


def describe(chain, body):
    result = dict(genesis=chain[::-1].hex(), sequence=struct.unpack_from("<Q", body, 4)[0],
                  previous_revision=body[12:44].hex(), action=OPERATIONS[body[44]])
    if body[44] < 2:
        result["miner_key_id"] = sha(body[45:]).hex()
    return result


def populate_parser(commands):
    group = commands.add_parser("authority", help="Manage the on-chain miner registry")
    actions = group.add_subparsers(dest="action", required=True)
    prepare = actions.add_parser("prepare")
    prepare.add_argument("operation", choices=OPERATIONS)
    prepare.add_argument("public_key", nargs="?", type=Path, help="Miner public key for grant or revoke")
    prepare.add_argument("--out", type=Path, required=True)
    sign = actions.add_parser("sign")
    sign.add_argument("request", type=Path)
    sign.add_argument("--key", type=Path, required=True)
    sign.add_argument("--pass-fd", type=int)
    sign.add_argument("--out", type=Path, required=True)
    submit = actions.add_parser("submit")
    submit.add_argument("request", type=Path)
    submit.add_argument("--signature", type=Path, action="append", required=True)


def authority(args, network, rpc):
    if args.action == "sign":
        chain, body = parse_request(args.request.read_bytes())
        if chain[::-1].hex() != network.genesis:
            raise ValueError("The request is for a different network")
        print(json.dumps(describe(chain, body), indent=2), flush=True)
        signature = LocalSigner(args.key, args.pass_fd).sign(tagged("Qbitcoin/MinerRegistry/v1", chain + body))
        write_new(args.out, signature)
        return
    if rpc("getblockhash", "0") != network.genesis:
        raise ValueError("The node is on a different network")
    chain = bytes.fromhex(network.genesis)[::-1]
    template = json.loads(rpc("getblocktemplate", GBT))
    prev = bytes.fromhex(template["registry_revision"])
    seq = template["registry_sequence"] + 1
    if args.action == "prepare":
        op = OPERATIONS.index(args.operation)
        if (op < 2) != bool(args.public_key):
            raise ValueError("A public key is required only for grant or revoke")
        public = public_key(args.public_key) if op < 2 else b""
        if op < 2 and (sha(public).hex() in template["authorized_miners"]) == (op == 1):
            raise ValueError("The miner already has the requested authorization status")
        if op >= 2 and template["mining_approval_required"] == (op == 3):
            raise ValueError("The network already has the requested mining policy")
        if op == 3 and not template["authorized_miners"]:
            raise ValueError("Register a miner before requiring approval")
        body = UPDATE + struct.pack("<Q",seq) + prev + bytes([op]) + public
        write_new(args.out, REQUEST + chain + body)
        print(json.dumps(describe(chain, body), indent=2))
        return
    request_chain, body = parse_request(args.request.read_bytes())
    if request_chain != chain or body[4:44] != struct.pack("<Q",seq) + prev or len(args.signature) != 2:
        raise ValueError("Expected the current registry revision and two signatures")
    genesis = json.loads(rpc("getblock", network.genesis, "2"))
    script = bytes.fromhex(genesis["tx"][0]["vout"][0]["scriptPubKey"]["hex"])
    if script[:2] != b"\x6a\x4d" or int.from_bytes(script[2:4],"little") != len(script)-4:
        raise ValueError("Missing signed genesis registry")
    _, admins = inspect(script[4:], regtest=network.hrp == "qbcrt")
    digest = tagged("Qbitcoin/MinerRegistry/v1", chain + body)
    proofs = {}
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        message, pub = temp/"digest", temp/"pub.der"
        message.write_bytes(digest)
        for path in args.signature:
            sig = path.read_bytes()
            if len(sig) != SIG_SIZE:
                raise ValueError("Invalid administrator signature length")
            for i, key in enumerate(admins):
                pub.write_bytes(SPKI+key)
                check = ["openssl","pkeyutl","-verify","-rawin","-pubin","-keyform","DER",
                         "-inkey",pub,"-in",message,"-sigfile",path]
                if subprocess.run(check,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode == 0:
                    proofs[i] = sig
                    break
    if len(proofs) != 2:
        raise ValueError("Two different authorized administrators must sign this request")
    payload = body + b"".join(bytes([i]) + sig for i,sig in sorted(proofs.items()))
    pending = args.datadir / network.subdir / "qbit-miner-update"
    pending.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=pending.parent, delete=False) as tmp:
        tmp.write(payload)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, pending)
    print(f"Registry update {seq} queued for the next locally mined block")


def block_id_bytes(block):
    header = bytes.fromhex(block[:168])
    if header[72:76] == struct.pack("<I", 0xff504e57):
        header = header[:72] + header[76:84]
    return sha(sha(header[:80]))


def block_signature(signer, worker, block, genesis, height):
    header_hash = block_id_bytes(block)
    digest = tagged("Qbitcoin/MinerBlock/v1", bytes.fromhex(genesis)[::-1] + struct.pack("<I",height) + header_hash)
    data = dict(block=block, genesis=genesis, height=height, signature=signer.sign(digest).hex())
    return subprocess.check_output([worker,"sealblock"],input=json.dumps(data),text=True).strip()
