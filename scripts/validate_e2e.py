#!/usr/bin/env python3
"""
Self-contained end-to-end validation for remote-ollama-herd-bridge.

Covers (roughly) each feature without any external Vast.ai/GPU node:
- CLI smoke + config/env parsing
- identify (manual + mocked Vast modes)
- tunnel (key prep, command build, real SSH localhost forward + readiness)
- herd handoff against installed ollama-herd (arg wiring / newer >=0.12 CLI)
- run/tunnel command flow over a real local SSH tunnel to a mock Ollama

Runs on localhost (root). Requires: python3, uv, ssh/sshd, openssh-client, openssh-server.
No Vast.ai API key or external node is required.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROHB = ROOT / "rohb"


def run(cmd, *, cwd=None, env=None, timeout=120, capture=True):
    return subprocess.run(
        cmd,
        cwd=cwd or str(ROHB),
        env=env,
        text=True,
        capture_output=capture,
        timeout=timeout,
    )


class MockOllama(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path in ("/api/tags", "/api/version"):
            payload = {"models": [{"name": "mock:latest"}], "version": "0.0.0-mock"}
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, fmt, *args):
        return


def start_mock_ollama(port: int) -> HTTPServer:
    srv = HTTPServer(("127.0.0.1", port), MockOllama)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


def make_sshd(tmp: Path, port: int) -> tuple[subprocess.Popen, Path]:
    ssh_dir = tmp / "ssh"
    ssh_dir.mkdir(parents=True, exist_ok=True)
    key = tmp / "id_ed25519"
    subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-f", str(key)], check=True, capture_output=True)
    auth = ssh_dir / "authorized_keys"
    auth.write_text(key.with_suffix(".pub").read_text())
    os.chmod(ssh_dir, 0o700)
    os.chmod(auth, 0o600)
    os.chmod(key, 0o600)
    host_key = tmp / "ssh_host_ed25519"
    subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-f", str(host_key)], check=True, capture_output=True)
    cfg = tmp / "sshd_config"
    cfg.write_text(
        "\n".join(
            [
                f"Port {port}",
                "ListenAddress 127.0.0.1",
                f"HostKey {host_key}",
                f"PidFile {tmp/'sshd.pid'}",
                f"AuthorizedKeysFile {auth}",
                "PasswordAuthentication no",
                "PubkeyAuthentication yes",
                "StrictModes no",
                "UsePAM no",
                "PermitRootLogin yes",
                "",
            ]
        )
    )
    proc = subprocess.Popen(["/usr/sbin/sshd", "-f", str(cfg), "-E", str(tmp / "sshd.log")])
    time.sleep(0.4)
    # preflight
    r = run(
        [
            "ssh",
            "-i",
            str(key),
            "-p",
            str(port),
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
            "-o",
            "IdentitiesOnly=yes",
            "root@127.0.0.1",
            "echo",
            "SSH_OK",
        ],
        timeout=15,
    )
    if r.returncode != 0 or "SSH_OK" not in r.stdout:
        raise RuntimeError(f"sshd preflight failed: rc={r.returncode} out={r.stdout} err={r.stderr} log={((tmp/'sshd.log').read_text()[-400:] if (tmp/'sshd.log').exists() else '')}")
    return proc, key


def wait_http(url: str, needle: str, tries: int = 40, delay: float = 0.5) -> str:
    last = None
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                body = resp.read().decode()
            if needle in body:
                return body
            last = body
        except Exception as e:
            last = e
        time.sleep(delay)
    raise RuntimeError(f"timed out waiting for {url}: {last}")


results: list[tuple[str, bool, str]] = []


def record(name: str, cond: bool, detail: str = ""):
    results.append((name, cond, detail))
    print(("PASS" if cond else "FAIL") + f" {name}" + (f" :: {detail}" if detail else ""))


def main() -> int:
    # 1) smoke
    r = run([sys.executable, "-m", "py_compile", "src/rohb/cli.py", "src/rohb/herd.py", "src/rohb/identify.py", "src/rohb/tunnel.py", "src/rohb/models.py"])
    record("compile", r.returncode == 0, (r.stderr or r.stdout)[-300:])

    r = run(["uv", "run", "rohb", "--help"])
    record("cli.help", r.returncode == 0 and "identify" in r.stdout and "run" in r.stdout and "tunnel" in r.stdout)

    r = run(["uv", "run", "rohb", "identify", "--host", "127.0.0.1", "--port", "22"])
    try:
        data = json.loads(r.stdout)
    except Exception:
        data = {}
    record("identify.manual", r.returncode == 0 and data.get("status") == "manual" and data.get("host") == "127.0.0.1" and data.get("port") == 22)

    r = run(["uv", "run", "herd-node", "--help"])
    record("herd_node.help", r.returncode == 0 and "--ollama-host" in r.stdout and "--router-url" in r.stdout and "--node-id" in r.stdout)

    # 2) arg handoff (regression for ollama-herd >=0.12)
    r = run([
        "uv","run","python","-c",
        (
            "import json,rohb.herd as h\n"
            "from rohb.models import HerdConfig\n"
            "called={}\n"
            "def fake(*a,**k): called['a']=a; called['k']=k; raise SystemExit(0)\n"
            "h.herd_node_app=fake\n"
            "try:\n"
            "  h.start_herd(HerdConfig(node_id='n1',router_url='http://r',ollama_host='http://127.0.0.1:11434',learn_capacity=True,log_level='DEBUG'))\n"
            "except SystemExit:\n"
            "  pass\n"
            "print(json.dumps(called))\n"
        ),
    ])
    try:
        d = json.loads(r.stdout.strip().splitlines()[-1])
        ok = d["a"][0] == ["--node-id","n1","--ollama-host","http://127.0.0.1:11434","--router-url","http://r","--learn-capacity","--log-level","DEBUG"] and d["k"].get("prog_name") == "herd-node"
        record("herd.arg_handoff", ok, str(d))
    except Exception as e:
        record("herd.arg_handoff", False, f"{e} out={r.stdout[-300:]} err={r.stderr[-300:]}")

    # 3) config/env
    r = run(["uv","run","python","-c", r'''
import os,json
os.environ.update({'VASTAI_HOST':'1.2.3.4','VASTAI_PORT':'4022','VASTAI_API_KEY':'k','VASTAI_INSTANCE_ID':'99','VASTAI_INSTANCE_LABEL':'router','VASTAI_INSTANCE_INDEX':'2','SSH_USER':'bob','SSH_IDENTITY_FILE':'/tmp/id','LOCAL_HOST':'127.0.0.1','LOCAL_PORT':'22222','REMOTE_HOST':'remote','REMOTE_PORT':'33333','WAIT_INTERVAL':'1.5','WAIT_MAX_RETRIES':'7','NODE_ID':'mynode','ROUTER_URL':'http://router','LEARN_CAPACITY':'true','LOG_LEVEL':'DEBUG'})
from rohb.models import IdentifyConfig,TunnelConfig,HerdConfig
i=IdentifyConfig.from_env(); t=TunnelConfig.from_env(); h=HerdConfig.from_env()
print(json.dumps({'i':i.__dict__,'t':t.__dict__,'h':h.__dict__}))
'''])
    try:
        d = json.loads(r.stdout.strip())
        record("config.identify.from_env", d['i']['host']=='1.2.3.4' and d['i']['port']==4022 and d['i']['instance_id']==99 and d['i']['instance_label']=='router' and d['i']['instance_index']==2)
        record("config.tunnel.from_env", d['t']['ssh_user']=='bob' and d['t']['local_port']==22222 and d['t']['remote_host']=='remote' and d['t']['wait_max_retries']==7)
        record("config.herd.from_env", d['h']['node_id']=='mynode' and d['h']['learn_capacity'] is True and d['h']['router_url']=='http://router')
    except Exception as e:
        record("config.from_env", False, f"{e} {r.stdout[-300:]} {r.stderr[-300:]}")

    # 4) identify mocked vast
    r = run(["uv","run","python","-c", r'''
import json,sys,types
class FakeVast:
    def __init__(self, api_key=None): self.api_key=api_key
    def show_instance(self, id):
        return {'id': id, 'public_ipaddr':'5.6.7.8','ssh_port':2222,'label':'manual','actual_status':'running'}
    def show_instances(self):
        return [
            {'id': 10, 'public_ipaddr':'1.1.1.1','ssh_port':1001,'label':'other','actual_status':'running'},
            {'id': 5, 'public_ipaddr':'2.2.2.2','ssh_port':1002,'label':'router','actual_status':'running'},
            {'id': 7, 'public_ipaddr':'3.3.3.3','ssh_port':1003,'label':'router','actual_status':'running'},
            {'id': 6, 'public_ipaddr':'4.4.4.4','ssh_port':1004,'label':'router','actual_status':'exited'},
        ]
mod = types.ModuleType('vastai'); mod.VastAI = FakeVast; sys.modules['vastai']=mod
from rohb.models import IdentifyConfig
from rohb.identify import identify
res={}
res['by_id']=identify(IdentifyConfig(api_key='k', instance_id=42)).__dict__
res['label0']=identify(IdentifyConfig(api_key='k', instance_label='router', instance_index=0)).__dict__
res['label1']=identify(IdentifyConfig(api_key='k', instance_label='router', instance_index=1)).__dict__
res['auto']=identify(IdentifyConfig(api_key='k')).__dict__
errs={}
try: identify(IdentifyConfig(api_key='k', instance_label='router', instance_index=9))
except Exception as e: errs['index']=str(e)
try: identify(IdentifyConfig(api_key=None, host=None, port=None))
except Exception as e: errs['nokey']=str(e)
class Empty(FakeVast):
    def show_instances(self): return [{'id':1,'actual_status':'exited'}]
sys.modules['vastai'].VastAI = Empty
# reimport to bind new class
del sys.modules['rohb.identify']
from rohb.identify import identify as identify2
try: identify2(IdentifyConfig(api_key='k'))
except Exception as e: errs['norun']=str(e)
res['errs']=errs
print(json.dumps(res))
'''])
    try:
        d = json.loads(r.stdout.strip())
        record("identify.by_id", d['by_id']['id']==42 and d['by_id']['host']=='5.6.7.8' and d['by_id']['port']==2222)
        record("identify.label_index", d['label0']['id']==5 and d['label1']['id']==7)
        record("identify.auto", d['auto']['id']==5)
        record("identify.err.index", 'No instance found' in d['errs'].get('index',''))
        record("identify.err.nokey", 'VASTAI_API_KEY' in d['errs'].get('nokey',''))
        record("identify.err.norunning", 'No running' in d['errs'].get('norun',''))
    except Exception as e:
        record("identify.mocked", False, f"{e} out={r.stdout[-400:]} err={r.stderr[-400:]}")

    # 5) tunnel unit (command + key prep)
    r = run(["uv","run","python","-c", r'''
import json,os,stat
from pathlib import Path
from rohb.models import TunnelConfig
from rohb.tunnel import build_ssh_command, prepare_private_key
cfg=TunnelConfig(ssh_user='root', ssh_identity_file='/tmp/mykey', local_host='127.0.0.1', local_port=11434, remote_host='localhost', remote_port=11434)
cmd=build_ssh_command('1.2.3.4', 4022, cfg)
os.environ['ROHB_SSH_DIR']='/tmp/rohb_sshtest'
os.environ['SSH_PRIVATE_KEY']='FAKEKEY\n'
p=prepare_private_key(); mode=oct(Path(p).stat().st_mode & 0o777); content=Path(p).read_text()
print(json.dumps({'cmd':cmd,'key':p,'mode':mode,'content':content}))
'''])
    try:
        d = json.loads(r.stdout.strip())
        cmd = d['cmd']
        record("tunnel.cmd", cmd[0]=='ssh' and '-N' in cmd and '127.0.0.1:11434:localhost:11434' in cmd and 'root@1.2.3.4' in cmd and '-i' in cmd)
        record("tunnel.key", d['key']=='/tmp/rohb_sshtest/id_rohb' and d['mode']=='0o600' and d['content']=='FAKEKEY\n')
    except Exception as e:
        record("tunnel.unit", False, f"{e} out={r.stdout[-400:]} err={r.stderr[-400:]}")

    # 6) real ssh tunnel forwarding + wait + herd live + cli run
    if shutil.which("sshd") is None:
        record("e2e.sshd", False, "sshd not installed (install openssh-server)")
        print_summary()
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="rohb-e2e-"))
    ssh_proc = None
    mock_srv = None
    def free_port():
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]
    try:
        mock_port = free_port()
        ssh_port = free_port()
        fwd_port = free_port()
        cli_port = free_port()
        run_port = free_port()
        mock_srv = start_mock_ollama(mock_port)
        wait_http(f"http://127.0.0.1:{mock_port}/api/tags", "mock:latest", tries=10)
        record("mock_ollama.up", True)

        ssh_proc, key = make_sshd(tmp, ssh_port)
        record("ssh.preflight", True)

        # python API tunnel forward
        r = run(["uv","run","python","-c", f'''
import json, urllib.request, sys
sys.path.insert(0,'src')
from rohb.models import TunnelConfig
from rohb.tunnel import start_tunnel, wait_for_tunnel
cfg=TunnelConfig(ssh_user='root', ssh_identity_file={str(key)!r}, local_host='127.0.0.1', local_port={fwd_port}, remote_host='127.0.0.1', remote_port={mock_port}, wait_interval=0.5, wait_max_retries=30)
proc=start_tunnel('127.0.0.1',{ssh_port},cfg)
try:
    wait_for_tunnel(proc,cfg)
    with urllib.request.urlopen('http://127.0.0.1:{fwd_port}/api/tags', timeout=2) as resp:
        body=resp.read().decode()
    print(body)
finally:
    proc.terminate(); proc.wait(timeout=3)
'''])
        record("tunnel.forward", r.returncode == 0 and 'mock:latest' in r.stdout, (r.stdout+r.stderr)[-400:])

        # CLI tunnel: capture to file (buffer) and probe forwarded port
        outf = open(tmp/'tunnel_out.txt','w')
        p = subprocess.Popen(['uv','run','rohb','tunnel','--host','127.0.0.1','--port',str(ssh_port),'--ssh-identity-file',str(key),'--ssh-user','root','--local-host','127.0.0.1','--local-port',str(cli_port),'--remote-host','127.0.0.1','--remote-port',str(mock_port),'--wait-interval','0.5','--wait-max-retries','30'], cwd=str(ROHB), stdout=outf, stderr=subprocess.STDOUT, text=True)
        forwarded = False
        try:
            wait_http(f'http://127.0.0.1:{cli_port}/api/tags','mock:latest', tries=30)
            forwarded = True
        except Exception as e:
            forwarded = False
        # give the CLI's own readiness loop time to observe and print
        deadline = time.time() + 10
        cli_out = ''
        while time.time() < deadline:
            outf.flush()
            cli_out = (tmp/'tunnel_out.txt').read_text()
            if 'Tunnel ready.' in cli_out or p.poll() is not None:
                break
            time.sleep(0.2)
        p.terminate()
        try: p.wait(timeout=5)
        except Exception: p.kill(); p.wait(timeout=5)
        outf.close()
        cli_out = (tmp/'tunnel_out.txt').read_text()
        record('tunnel.cli.forward', forwarded, cli_out[-400:])
        record('tunnel.cli.output', '"status": "manual"' in cli_out and 'Tunnel ready.' in cli_out, cli_out[-400:])

        # herd live handoff (mock ollama reachable; dummy router unreachable) - should NOT be an arg/type error
        p = subprocess.Popen(['uv','run','python','-c', f"import sys; sys.path.insert(0,'src'); from rohb.models import HerdConfig; from rohb.herd import start_herd; start_herd(HerdConfig(node_id='ci-node', router_url='http://127.0.0.1:19999', ollama_host='http://127.0.0.1:{mock_port}', log_level='DEBUG'))"], cwd=str(ROHB), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        time.sleep(8)
        p.send_signal(signal.SIGTERM)
        try: hout = p.communicate(timeout=10)[0]
        except Exception: p.kill(); hout = p.communicate()[0]
        no_arg_error = ('TypeError' not in hout and 'No such option' not in hout and 'unexpected keyword' not in hout.lower())
        saw = ('ci-node' in hout and f'http://127.0.0.1:{mock_port}' in hout)
        record('herd.live.handoff', no_arg_error and saw, hout[-500:])

        # full CLI run (tunnel + wait + herd) against mock ollama
        outf = open(tmp/'run_out.txt','w')
        p = subprocess.Popen(['uv','run','rohb','run','--host','127.0.0.1','--port',str(ssh_port),'--ssh-identity-file',str(key),'--ssh-user','root','--local-host','127.0.0.1','--local-port',str(run_port),'--remote-host','127.0.0.1','--remote-port',str(mock_port),'--wait-interval','0.5','--wait-max-retries','30','--node-id','cli-run-node','--router-url','http://127.0.0.1:19999','--log-level','DEBUG'], cwd=str(ROHB), stdout=outf, stderr=subprocess.STDOUT, text=True)
        time.sleep(12)
        p.send_signal(signal.SIGTERM)
        try: p.wait(timeout=10)
        except Exception: p.kill(); p.wait(timeout=5)
        outf.close()
        rout = (tmp/'run_out.txt').read_text()
        record('run.cli.waited_and_started', '"status": "manual"' in rout and 'Tunnel ready.' in rout and 'cli-run-node' in rout and f'http://127.0.0.1:{run_port}' in rout, rout[-600:])
        record('run.cli.no_arg_error', 'TypeError' not in rout and 'No such option' not in rout, rout[-400:])

    finally:
        if mock_srv: mock_srv.shutdown()
        if ssh_proc:
            ssh_proc.terminate()
            try: ssh_proc.wait(timeout=3)
            except Exception: ssh_proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)

    print_summary()
    return 0 if all(ok for _, ok, _ in results) else 1


def print_summary():
    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n=== SUMMARY: {passed}/{total} passed ===")
    for name, ok, detail in results:
        if not ok:
            print(f"FAIL: {name}: {detail}")


if __name__ == '__main__':
    sys.exit(main())
