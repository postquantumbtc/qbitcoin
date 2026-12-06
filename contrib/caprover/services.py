#!/usr/bin/env python3
"""Configure and deploy QBIT services on the CapRover manager. Read its API token from stdin."""
import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import urllib.request
from pathlib import Path

CHAINS = {"main": 9332, "aden": 49332}
APPS = {
    "qbit-core-main": ("core", "/var/lib/qbitcoin", None),
    "qbit-core-aden": ("core", "/var/lib/qbitcoin", None),
    "qbit-explorer": ("explorer", "/var/lib/qbit-explorer", "explorer.postquantumbtc.org"),
    "qbit-web": ("web", None, "postquantumbtc.org"),
    "qbit-swap": ("swap", None, "swap.postquantumbtc.org"),
    "qbit-wallet": ("wallet", None, "wallet.postquantumbtc.org"),
}


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def state():
    return json.loads(Path("/captain/data/config-captain.json").read_text())


def api(token, path, body, method="POST"):
    req = urllib.request.Request("http://127.0.0.1:3000/api/v2/"+path, json.dumps(body).encode(),
        {"Content-Type": "application/json", "x-namespace": "captain", "x-captain-auth": token}, method=method)
    with urllib.request.urlopen(req, timeout=240) as response:
        result = json.load(response)
    if result["status"] not in (100, 101, 102):
        raise SystemExit(f"{path} ({result['status']}): {result.get('description','')}")
    return result.get("data")


def project_id(token, create=False):
    def lookup():
        return next((p["id"] for p in state()["projectsDefinitions"].values()
                     if p["name"] == "qbit" and not p.get("parentProjectId")), None)
    project = lookup()
    if not project and create:
        api(token, "user/projects/register/", {"name": "qbit", "description": "Qbitcoin network services", "parentProjectId": ""})
        project = lookup()
    if not project:
        raise SystemExit("The qbit project does not exist.")
    return project


def check_owner(name, project):
    current = state()["appDefinitions"].get(name)
    if current is not None and current.get("projectId") != project:
        raise SystemExit(f"{name} belongs to a different project.")
    return current


def rpc_credentials():
    import fcntl
    root = Path("/opt/qbit/shared")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / "rpc.json"
    with (root / ".rpc.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = json.loads(path.read_text()) if path.exists() else {}
        values = {}
        for net in CHAINS:
            if net in old:
                values[net] = old[net]
            else:
                values[net] = {user: [secrets.token_hex(16), secrets.token_urlsafe(36)]
                               for user in ("explorer", "wallet")}
        if old == values:
            return values
        tmp = root / (".rpc-"+secrets.token_hex(8))
        try:
            with os.fdopen(os.open(tmp, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), "w") as out:
                json.dump(values, out)
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        return values


def proxy_config():
    captain = docker("ps", "-q", "--filter", "label=com.docker.swarm.service.name=captain-captain")
    template = docker("exec", captain, "cat", "/usr/src/app/template/server-block-conf.ejs")
    marker = "proxy_set_header Host $host;"
    if template.count(marker) != 1:
        raise SystemExit("Inspect the CapRover proxy template before setting the trusted ingress header.")
    return template.replace(marker, marker + "\n                proxy_set_header X-Qbit-Edge $realip_remote_addr;")


def configure(token):
    project = project_id(token, create=True)
    credentials = rpc_credentials()
    subnet = docker("network", "inspect", "captain-overlay-network", "--format", "{{(index .IPAM.Config 0).Subnet}}")
    node = docker("info", "--format", "{{.Swarm.NodeID}}")
    for name, (role, volume, domain) in APPS.items():
        if check_owner(name, project) is None:
            api(token, "user/apps/appDefinitions/register/", {"appName": name, "projectId": project, "hasPersistentData": bool(volume)})
        env = {}
        settings = {"appName": name, "projectId": project, "notExposeAsWebApp": not domain, "instanceCount": 1,
                    "containerHttpPort": 8080, "ports": [], "volumes": [], "tags": [{"tagName": "qbit"}]}
        if volume:
            settings.update(nodeId=node, volumes=[{"containerPath": volume, "volumeName": name+"-data"}])
        if role == "core":
            net = name.removeprefix("qbit-core-")
            env.update(QBIT_NETWORK=net, QBIT_RPC_SUBNET=subnet, QBIT_BOOTSTRAP_MINING="1" if net == "main" else "0")
            for user, (salt, password) in credentials[net].items():
                digest = hmac.new(salt.encode(), password.encode(), hashlib.sha256).hexdigest()
                env["QBIT_"+user.upper()+"_RPCAUTH"] = f"{user}:{salt}${digest}"
        elif role in ("explorer", "wallet"):
            for net, port in CHAINS.items():
                prefix = "QBIT_"+net.upper()+"_RPC_"
                env.update({prefix+"HOST": "srv-captain--qbit-core-"+net, prefix+"PORT": str(port),
                            prefix+"USER": role, prefix+"PASSWORD": credentials[net][role][1]})
        elif role == "web":
            settings.update(websocketSupport=True, customNginxConfig=proxy_config())
        settings["envVars"] = [{"key": k, "value": v} for k, v in env.items()]
        api(token, "user/apps/appDefinitions/update/", settings, "PATCH")
        print(name, "configured", flush=True)


def publish(token, image_tag, names, commit=None):
    project = project_id(token)
    for name in names:
        app = check_owner(name, project)
        if not app:
            raise SystemExit("Register "+name+" first.")
        role, _, domain = APPS[name]
        image = "qbit-"+role+":"+image_tag
        if commit:
            revision = docker("image", "inspect", image, "--format",
                              '{{index .Config.Labels "org.opencontainers.image.revision"}}')
            if revision != commit:
                raise SystemExit(f"{image} has a different source revision.")
        else:
            docker("image", "inspect", image, "--format", "{{.Id}}")
        definition = {"schemaVersion": 2, "dockerfileLines": ["FROM "+image, 'LABEL org.qbitcoin.project="qbit"']}
        api(token, "user/apps/appData/"+name+"/", {"captainDefinitionContent": json.dumps(definition)})
        print(name, "deployment submitted", flush=True)
        if domain:
            owners = {d["publicDomain"]: n for n, a in state()["appDefinitions"].items() for d in a.get("customDomain", [])}
            if domain in owners and owners[domain] != name:
                raise SystemExit(domain+" is assigned to another app.")
            if domain not in owners:
                api(token, "user/apps/appDefinitions/customdomain/", {"appName": name, "customDomain": domain})
            print(name, domain, flush=True)


def enable_https(token, names):
    project = project_id(token)
    for name in names:
        domain = APPS[name][2]
        app = check_owner(name, project)
        registered = next((d for d in (app or {}).get("customDomain", []) if d["publicDomain"] == domain), None)
        if registered is None:
            raise SystemExit(f"Publish {name} and attach {domain} before enabling HTTPS.")
        if registered.get("hasSsl"):
            print(domain, "HTTPS already enabled", flush=True)
            continue
        api(token, "user/apps/appDefinitions/enablecustomdomainssl/", {"appName": name, "customDomain": domain})
        print(domain, "HTTPS enabled", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("configure", "publish", "enable-https"))
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--commit", help="Full source commit of the built image")
    source.add_argument("--release", help="Existing image tag for a web service")
    parser.add_argument("apps", nargs="*", choices=None)
    opts = parser.parse_intermixed_args()
    token = json.load(sys.stdin)["token"]
    if opts.action == "configure":
        configure(token)
    elif opts.action == "enable-https":
        public_apps = [name for name, (_, _, domain) in APPS.items() if domain]
        if opts.release or opts.commit or any(name not in public_apps for name in opts.apps):
            parser.error("Use enable-https with registered public qbit app names.")
        enable_https(token, opts.apps or public_apps)
    else:
        apps = opts.apps or list(APPS)
        if any(name not in APPS for name in apps):
            parser.error("Choose a registered QBIT service.")
        if opts.commit:
            if not re.fullmatch("[0-9a-f]{40}", opts.commit):
                parser.error("Supply a full 40-character Git commit.")
            publish(token, "git-"+opts.commit, apps, commit=opts.commit)
        elif any(APPS[name][0] == "core" for name in apps):
            parser.error("Core deployments require --commit.")
        elif opts.release and re.fullmatch("[a-z0-9.-]+", opts.release):
            publish(token, opts.release, apps)
        else:
            parser.error("Supply the source commit or the service image tag.")
