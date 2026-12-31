"""Disposable isolated execution boundary for generated code (SPEC §8 G).

Every byte of model-generated code runs ONLY inside a bounded bubblewrap
sandbox: isolated mount namespace (the host root is never mounted — only the
read-only runtime trees a Python interpreter needs), isolated
pid/network/ipc/user namespaces, minimal /proc and /dev, no environment
inheritance (``--clearenv``), a fixed deterministic Python environment, and a
hard wall-clock ``timeout`` under the caller's task budget (fail-closed).

Isolation layout inside the sandbox:
- ``/work``  read-only bind of a fresh disposable work directory holding the
  frozen candidate/tests tree. Generated code cannot modify, remove or add
  anything under ``/work`` — test or candidate tampering is structurally
  impossible, which is the frozen "reject test changes" gate.
- ``/tmp``   fresh tmpfs scratch (HOME/TMPDIR); it never touches the host
  tmp and evaporates with the namespace. Host-side working directories are
  created under ``PROJECT_ROOT/tmp/m2-model-baseline/sandbox`` — never the
  system /tmp.
- Captures: this host process opens both capture files (regular, ``0600``,
  ``O_NOFOLLOW``) in its own private scratch directory BEFORE launch, passes
  those descriptors to the sandbox as stdout/stderr, and afterwards reads
  the SAME descriptors back with a hard byte cap. There is no ``/out``
  mount and no writable capture directory inside the sandbox; the only
  capture path exposed there is a bind of the host-opened stderr inode
  itself, so a generated program cannot replace a capture with a symlink
  (the host never reopens any capture name after launch) and no read can
  escape the deadline (the cap bounds the read itself, not a whole-file
  read).

CPU/address-space/file-size/fd limits are inherited before boundary launch;
the process-count limit is applied inside the new user namespace so unrelated
host-UID processes cannot exhaust it. A host-side timeout also bounds startup.
Captured output is bounded twice: RLIMIT_FSIZE caps the stream files and the
read-back cap bounds what this module ever returns.

The record this module returns is the ONLY thing scoring consumes. It
preserves the exact executable/generated-code/test identities (sha-256 of
every file written plus the canonical argv) and never carries any
elapsed-time field, so offline reconstruction from saved evidence is
deterministic for the same model output. The canonical argv redacts the
random host work directory to its stable sandbox mount point (``/work``);
the launch-status descriptor number is recorded as a fixed placeholder.

Honesty rules:
- ``available: false`` is an integration condition (boundary not usable,
  bwrap launch denied, namespace setup failure, frozen executable missing)
  — never a model finding. Launch status travels on a separate control
  descriptor (the sandbox stderr until the frozen launcher redirects it):
  ``bwrap``/``timeout`` setup diagnostics and the launcher marker share that
  pipe, and the candidate never holds a descriptor to it, so captured model
  output can neither forge nor erase a launch. The launcher writes the
  marker only AFTER it has resolved the frozen executable to an absolute,
  existing, executable file — a missing interpreter fails with no marker.
- A response with no extractable code block is a deterministic decisive
  format failure for the task, reported through ``extracted.found: false``
  (available boundary, nothing executed).
Stdlib only (json, math, os, re, resource, shutil, subprocess, tempfile).
"""
import json
import math
import os
import re
import resource
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_SCRATCH_ROOT = Path(os.environ.get("WELP_SCRATCH_ROOT", PROJECT_ROOT / "tmp"))
SCRATCH_ROOT = _DEFAULT_SCRATCH_ROOT
_DEFAULT_WORKSPACE_ROOT = _DEFAULT_SCRATCH_ROOT / "m2-model-baseline" / "sandbox"
WORKSPACE_ROOT = _DEFAULT_WORKSPACE_ROOT


def scratch_root() -> Path:
    """Resolve effective scratch root dynamically from WELP_SCRATCH_ROOT."""
    raw = os.environ.get("WELP_SCRATCH_ROOT")
    if raw is not None and raw.strip():
        return Path(raw)
    return PROJECT_ROOT / "tmp"


def workspace_root() -> Path:
    """Resolve effective sandbox workspace root, honoring explicit monkeypatches."""
    if WORKSPACE_ROOT != _DEFAULT_WORKSPACE_ROOT:
        return Path(WORKSPACE_ROOT)
    return scratch_root() / "m2-model-baseline" / "sandbox"

# Fail-closed bound: any larger requested timeout is a caller defect, not a
# clamp target. The task budget owner passes its own value.
MAX_TIMEOUT_SECONDS = 600
_TIMEOUT_KILL_GRACE_SECONDS = 5
# Host-side ceiling on the whole bwrap lifecycle (startup + run + kill grace).
_HOST_STARTUP_GRACE_SECONDS = 30
# Read-back cap per captured stream; RLIMIT_FSIZE bounds the files too.
_MAX_CAPTURE_BYTES = 2 * 1024 * 1024
# Cap on the boundary control channel (bwrap/timeout diagnostics + marker).
_MAX_CONTROL_BYTES = 4096
#: Written by the frozen launcher to the boundary control descriptor after
#: the frozen executable has been verified; its absence proves the boundary
#: itself failed (integration, never model data). The candidate never holds
#: the control descriptor, so it cannot forge or erase the marker.
BOUNDARY_MARKER = "welp-sandbox-boundary-v1"
#: Written by the trusted in-sandbox launcher supervisor on the private
#: control channel only after its own child deadline fires. A candidate
#: exiting 124/137 on its own therefore cannot forge a timeout attribution.
TIMEOUT_MARKER = "welp-sandbox-timeout-v1"
#: Authoritative test-verdict driver markers.
#: New coding sandbox runs use the process-isolated host oracle
#: (welp-sandbox-isolated-oracle/1): untrusted candidate code executes only in
#: a separate bwrap worker with no unittest runner or verdict channel, while
#: the trusted host controller owns expected tests, assertions, completion
#: accounting, and the final verdict. Historical v2/v1/legacy markers remain
#: readable for deterministic replay.
UNITTEST_DRIVER_MARKER_V1 = "welp-sandbox-unittest-driver/1"
UNITTEST_DRIVER_MARKER_V2 = "welp-sandbox-unittest-driver/2"
UNITTEST_DRIVER_MARKER = "welp-sandbox-isolated-oracle/1"
_CANDIDATE_WORKER_PATH = "/work/__welp_candidate_worker__.py"
_RPC_OUT_FD_TOKEN = "<host-rpc-out-fd>"
_MAX_RPC_LINE_BYTES = 1024 * 1024

_WIRE_CODEC = (
    "import math as _math\n"
    "def _w_encode(_v):\n"
    "    if _v is None or isinstance(_v, (bool, int, str)):\n"
    "        return _v\n"
    "    if isinstance(_v, float):\n"
    "        if _math.isfinite(_v):\n"
    "            return _v\n"
    "        return {'__welp_type__': 'float', 'repr': repr(_v)}\n"
    "    if isinstance(_v, list):\n"
    "        return [_w_encode(_x) for _x in _v]\n"
    "    if isinstance(_v, tuple):\n"
    "        return {'__welp_type__': 'tuple', 'items': [_w_encode(_x) for _x in _v]}\n"
    "    if isinstance(_v, set):\n"
    "        return {'__welp_type__': 'set', 'items': [_w_encode(_x) for _x in sorted(_v, key=repr)]}\n"
    "    if isinstance(_v, bytes):\n"
    "        return {'__welp_type__': 'bytes', 'hex': _v.hex()}\n"
    "    if isinstance(_v, dict):\n"
    "        if all(isinstance(_k, str) for _k in _v) and '__welp_type__' not in _v:\n"
    "            return {_k: _w_encode(_val) for _k, _val in _v.items()}\n"
    "        return {'__welp_type__': 'dict', 'items': [[_w_encode(_k), _w_encode(_val)] for _k, _val in _v.items()]}\n"
    "    raise TypeError(f'non-serializable value of type {type(_v).__name__}')\n"
    "def _w_decode(_v):\n"
    "    if isinstance(_v, list):\n"
    "        return [_w_decode(_x) for _x in _v]\n"
    "    if isinstance(_v, dict):\n"
    "        _t = _v.get('__welp_type__')\n"
    "        if _t == 'tuple':\n"
    "            return tuple(_w_decode(_x) for _x in _v['items'])\n"
    "        if _t == 'set':\n"
    "            return {_w_decode(_x) for _x in _v['items']}\n"
    "        if _t == 'bytes':\n"
    "            return bytes.fromhex(_v['hex'])\n"
    "        if _t == 'float':\n"
    "            return float(_v['repr'])\n"
    "        if _t == 'dict':\n"
    "            return {_w_decode(_k): _w_decode(_val) for _k, _val in _v['items']}\n"
    "        return {_k: _w_decode(_val) for _k, _val in _v.items()}\n"
    "    return _v\n"
)

_CANDIDATE_WORKER = (
    "import importlib, json, os, sys\n"
    + _WIRE_CODEC +
    "def _run_worker():\n"
    "    _rfd = int(os.environ.pop('WELP_RPC_OUT_FD'))\n"
    "    _out = os.fdopen(_rfd, 'w', encoding='utf-8')\n"
    "    _in = sys.stdin\n"
    "    _mod_name = sys.argv[1]\n"
    "    _top = sys.argv[2]\n"
    "    _search = '/work' if _top in ('', '.', '-') else os.path.join('/work', _top)\n"
    "    sys.path.insert(0, _search)\n"
    "    def _send(_obj):\n"
    "        _out.write(json.dumps(_obj, separators=(',', ':')) + '\\n')\n"
    "        _out.flush()\n"
    "    try:\n"
    "        _mod = importlib.import_module(_mod_name)\n"
    "    except Exception as _exc:\n"
    "        _send({'id': 0, 'ok': False, 'exc_type': type(_exc).__name__, 'exc_msg': str(_exc)})\n"
    "        return\n"
    "    _send({'id': 0, 'ok': True})\n"
    "    for _line in _in:\n"
    "        if not _line.strip():\n"
    "            continue\n"
    "        _req = json.loads(_line)\n"
    "        _op = _req.get('op')\n"
    "        _rid = _req.get('id')\n"
    "        if _op == 'shutdown':\n"
    "            break\n"
    "        try:\n"
    "            if _op == 'getattr':\n"
    "                _name = _req['name']\n"
    "                if not hasattr(_mod, _name):\n"
    "                    _send({'id': _rid, 'ok': False, 'exc_type': 'AttributeError',\n"
    "                           'exc_msg': f'module {_mod_name!r} has no attribute {_name!r}'})\n"
    "                else:\n"
    "                    _val = getattr(_mod, _name)\n"
    "                    if callable(_val):\n"
    "                        _send({'id': _rid, 'ok': True, 'kind': 'callable'})\n"
    "                    else:\n"
    "                        _send({'id': _rid, 'ok': True, 'kind': 'value', 'value': _w_encode(_val)})\n"
    "            elif _op == 'call':\n"
    "                _fn = getattr(_mod, _req['name'])\n"
    "                _args = [_w_decode(_x) for _x in _req.get('args', [])]\n"
    "                _kwargs = {_k: _w_decode(_v) for _k, _v in _req.get('kwargs', {}).items()}\n"
    "                _res = _fn(*_args, **_kwargs)\n"
    "                _send({'id': _rid, 'ok': True, 'result': _w_encode(_res),\n"
    "                       'post_args': _w_encode(_args), 'post_kwargs': _w_encode(_kwargs)})\n"
    "            else:\n"
    "                _send({'id': _rid, 'ok': False, 'exc_type': 'ValueError', 'exc_msg': f'unknown op {_op!r}'})\n"
    "        except Exception as _exc:\n"
    "            _send({'id': _rid, 'ok': False, 'exc_type': type(_exc).__name__, 'exc_msg': str(_exc)})\n"
    "_run_worker()\n"
)

_TRUSTED_CONTROLLER = (
    "import ast, builtins, fnmatch, json, os, sys, types, unittest\n"
    + _WIRE_CODEC +
    "_MAX_LINE = " + str(_MAX_RPC_LINE_BYTES) + "\n"
    "def _count_ast_tests(_paths):\n"
    "    _total = 0\n"
    "    for _p in _paths:\n"
    "        try:\n"
    "            with open(_p, 'r', encoding='utf-8') as _fh:\n"
    "                _tree = ast.parse(_fh.read(), filename=_p)\n"
    "        except Exception:\n"
    "            continue\n"
    "        for _node in _tree.body:\n"
    "            if isinstance(_node, ast.ClassDef):\n"
    "                for _item in _node.body:\n"
    "                    if isinstance(_item, (ast.FunctionDef, ast.AsyncFunctionDef)) and _item.name.startswith('test'):\n"
    "                        _total += 1\n"
    "    return _total\n"
    "def _sync_mutable(_orig, _post):\n"
    "    if isinstance(_orig, dict) and isinstance(_post, dict):\n"
    "        if _orig != _post:\n"
    "            _orig.clear()\n"
    "            _orig.update(_post)\n"
    "    elif isinstance(_orig, list) and isinstance(_post, list):\n"
    "        if _orig != _post:\n"
    "            _orig[:] = _post\n"
    "def _raise_remote(_exc_type, _exc_msg):\n"
    "    _cls = getattr(builtins, _exc_type, None)\n"
    "    if isinstance(_cls, type) and issubclass(_cls, BaseException):\n"
    "        raise _cls(_exc_msg)\n"
    "    raise RuntimeError(f'{_exc_type}: {_exc_msg}')\n"
    "def _main():\n"
    "    _req_fd = int(sys.argv[1])\n"
    "    _resp_fd = int(sys.argv[2])\n"
    "    _trusted_dir = sys.argv[3]\n"
    "    _target_mod = sys.argv[4]\n"
    "    _mode = sys.argv[5]\n"
    "    _args = sys.argv[6:]\n"
    "    _req_f = os.fdopen(_req_fd, 'w', encoding='utf-8')\n"
    "    _resp_f = os.fdopen(_resp_fd, 'rb')\n"
    "    def _recv(_expected_id):\n"
    "        _raw = _resp_f.readline(_MAX_LINE + 1)\n"
    "        if not _raw:\n"
    "            raise RuntimeError('candidate worker closed connection without response')\n"
    "        if len(_raw) > _MAX_LINE or not _raw.endswith(b'\\n'):\n"
    "            raise RuntimeError('candidate worker response exceeded protocol limit')\n"
    "        try:\n"
    "            _msg = json.loads(_raw.decode('utf-8'))\n"
    "        except Exception as _exc:\n"
    "            raise RuntimeError(f'candidate worker emitted invalid protocol JSON: {_exc}')\n"
    "        if not isinstance(_msg, dict) or _msg.get('id') != _expected_id:\n"
    "            raise RuntimeError('candidate worker protocol sequence mismatch')\n"
    "        return _msg\n"
    "    _seq = [0]\n"
    "    def _rpc(_payload):\n"
    "        _seq[0] += 1\n"
    "        _rid = _seq[0]\n"
    "        _payload['id'] = _rid\n"
    "        try:\n"
    "            _req_f.write(json.dumps(_payload, separators=(',', ':')) + '\\n')\n"
    "            _req_f.flush()\n"
    "        except BrokenPipeError:\n"
    "            raise RuntimeError('candidate worker terminated unexpectedly')\n"
    "        return _recv(_rid)\n"
    "    if _mode == 'module':\n"
    "        _test_files = [os.path.join(_trusted_dir, _args[0] + '.py')]\n"
    "        _search_root = _trusted_dir\n"
    "    else:\n"
    "        _start_rel, _top_rel, _pattern = _args[0], _args[1], _args[2]\n"
    "        _start = os.path.join(_trusted_dir, _start_rel) if _start_rel not in ('', '.') else _trusted_dir\n"
    "        _top = None if _top_rel == '-' else os.path.join(_trusted_dir, _top_rel)\n"
    "        _search_root = _top or _trusted_dir\n"
    "        _test_files = []\n"
    "        for _root, _, _names in os.walk(_start):\n"
    "            for _n in sorted(_names):\n"
    "                if fnmatch.fnmatch(_n, _pattern) and _n.endswith('.py'):\n"
    "                    _test_files.append(os.path.join(_root, _n))\n"
    "    _expected = _count_ast_tests(_test_files)\n"
    "    try:\n"
    "        _ready = _recv(0)\n"
    "    except Exception as _exc:\n"
    "        print(json.dumps({'authority': 'host_isolated_oracle', 'expected': _expected,\n"
    "                          'ran': 0, 'passed': 0, 'failures': 0, 'errors': max(1, _expected),\n"
    "                          'skipped': 0, 'ok': False, 'worker_error': str(_exc)}))\n"
    "        return\n"
    "    if not _ready.get('ok'):\n"
    "        print(json.dumps({'authority': 'host_isolated_oracle', 'expected': _expected,\n"
    "                          'ran': 0, 'passed': 0, 'failures': 0, 'errors': max(1, _expected),\n"
    "                          'skipped': 0, 'ok': False,\n"
    "                          'worker_error': f\"{_ready.get('exc_type')}: {_ready.get('exc_msg')}\"}))\n"
    "        return\n"
    "    class _ProxyCallable:\n"
    "        def __init__(self, _name):\n"
    "            self._name = _name\n"
    "            self.__name__ = _name\n"
    "        def __call__(self, *args, **kwargs):\n"
    "            _resp = _rpc({'op': 'call', 'name': self._name,\n"
    "                          'args': _w_encode(list(args)),\n"
    "                          'kwargs': _w_encode(dict(kwargs))})\n"
    "            if not _resp.get('ok'):\n"
    "                _raise_remote(_resp.get('exc_type', 'RuntimeError'), _resp.get('exc_msg', ''))\n"
    "            _post_args = _w_decode(_resp.get('post_args', []))\n"
    "            for _a, _pa in zip(args, _post_args):\n"
    "                _sync_mutable(_a, _pa)\n"
    "            _post_kw = _w_decode(_resp.get('post_kwargs', {}))\n"
    "            for _k, _v in kwargs.items():\n"
    "                if _k in _post_kw:\n"
    "                    _sync_mutable(_v, _post_kw[_k])\n"
    "            return _w_decode(_resp.get('result'))\n"
    "    class _CandidateProxyModule(types.ModuleType):\n"
    "        def __getattr__(self, _name):\n"
    "            if _name.startswith('__') and _name.endswith('__'):\n"
    "                raise AttributeError(_name)\n"
    "            _resp = _rpc({'op': 'getattr', 'name': _name})\n"
    "            if not _resp.get('ok'):\n"
    "                _raise_remote(_resp.get('exc_type', 'AttributeError'), _resp.get('exc_msg', ''))\n"
    "            if _resp.get('kind') == 'callable':\n"
    "                return _ProxyCallable(_name)\n"
    "            return _w_decode(_resp.get('value'))\n"
    "    sys.path.insert(0, _search_root)\n"
    "    _parts = _target_mod.split('.')\n"
    "    for _i in range(1, len(_parts)):\n"
    "        _pkg_name = '.'.join(_parts[:_i])\n"
    "        if _pkg_name not in sys.modules:\n"
    "            _pkg = types.ModuleType(_pkg_name)\n"
    "            _pkg_dir = os.path.join(_search_root, *_parts[:_i])\n"
    "            _pkg.__path__ = [_pkg_dir] if os.path.isdir(_pkg_dir) else []\n"
    "            sys.modules[_pkg_name] = _pkg\n"
    "    _proxy = _CandidateProxyModule(_target_mod)\n"
    "    sys.modules[_target_mod] = _proxy\n"
    "    if len(_parts) > 1:\n"
    "        setattr(sys.modules['.'.join(_parts[:-1])], _parts[-1], _proxy)\n"
    "    _passed, _failed, _errored, _skipped = [], [], [], []\n"
    "    class _TrustedResult(unittest.TestResult):\n"
    "        def addSuccess(self, test):\n"
    "            super().addSuccess(test)\n"
    "            _passed.append(test.id())\n"
    "        def addFailure(self, test, err):\n"
    "            super().addFailure(test, err)\n"
    "            _failed.append(test.id())\n"
    "        def addError(self, test, err):\n"
    "            super().addError(test, err)\n"
    "            _errored.append(test.id())\n"
    "        def addSkip(self, test, reason):\n"
    "            super().addSkip(test, reason)\n"
    "            _skipped.append(test.id())\n"
    "        def addExpectedFailure(self, test, err):\n"
    "            super().addExpectedFailure(test, err)\n"
    "            _failed.append(test.id())\n"
    "        def addUnexpectedSuccess(self, test):\n"
    "            super().addUnexpectedSuccess(test)\n"
    "            _failed.append(test.id())\n"
    "    if _mode == 'module':\n"
    "        _suite = unittest.TestLoader().loadTestsFromName(_args[0])\n"
    "    else:\n"
    "        _suite = unittest.TestLoader().discover(_start, pattern=_pattern, top_level_dir=_top)\n"
    "    unittest.TextTestRunner(verbosity=2, stream=sys.stderr, resultclass=_TrustedResult).run(_suite)\n"
    "    try:\n"
    "        _req_f.write(json.dumps({'id': -1, 'op': 'shutdown'}) + '\\n')\n"
    "        _req_f.flush()\n"
    "    except OSError:\n"
    "        pass\n"
    "    _ran = len(_passed) + len(_failed) + len(_errored) + len(_skipped)\n"
    "    _ok = bool(_ran >= max(1, _expected) and len(_passed) == _ran\n"
    "               and not _failed and not _errored and not _skipped)\n"
    "    print(json.dumps({'authority': 'host_isolated_oracle', 'expected': _expected,\n"
    "                      'ran': _ran, 'passed': len(_passed), 'failures': len(_failed),\n"
    "                      'errors': len(_errored), 'skipped': len(_skipped), 'ok': _ok}))\n"
    "_main()\n"
)

# Frozen resource bounds for every sandboxed process tree (documented, equal
# for all tasks; engineering safety bounds, never model-performance gates).
RLIMIT_ADDRESS_SPACE_BYTES = 2 * 1024**3
RLIMIT_CPU_GRACE_SECONDS = _TIMEOUT_KILL_GRACE_SECONDS
RLIMIT_NPROC = 64
RLIMIT_FSIZE_BYTES = 64 * 1024**2
RLIMIT_NOFILE = 256

_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)[ \t]*\r?\n(.*?)\r?\n?```", re.DOTALL)
_PYTHON_FENCE_LANGS = {"python", "python3", "py"}

# Path of the candidate stderr capture inside the sandbox: a bind of the
# host-opened stderr file descriptor (one inode, not a writable directory),
# used only by the frozen launcher to re-point the candidate stderr.
_SANDBOX_STDERR = "/dev/.welp-capture-stderr"
# Canonical-argv placeholder standing in for the launch-status descriptor
# number, so the recorded argv is deterministic across runs.
_STDERR_FD_TOKEN = "<host-stderr-fd>"

# In-sandbox frozen launcher: resolves the frozen executable (execv does not
# search PATH; it is exec'd only after the resolved file is verified to
# exist and be executable, so a missing interpreter fails BEFORE any launch
# marker), re-points the candidate stderr at _SANDBOX_STDERR, reports the
# verified launch on the private control descriptor (which the candidate
# never holds), then execs the frozen command verbatim (same pid, same argv
# tail). Exit 127 = frozen executable/capture bind unavailable (integration);
# exit 126 = kernel refused exec of a verified executable (residual, exotic).
_LAUNCHER = (
    "import os, sys, resource, signal, subprocess\n"
    "_seconds = float(sys.argv[1])\n"
    "_grace = float(sys.argv[2])\n"
    "_a = sys.argv[3:]\n"
    "_e = _a[0]\n"
    "if not os.path.isabs(_e):\n"
    "    _h = None\n"
    "    for _d in os.get_exec_path():\n"
    "        _p = os.path.join(_d, _e)\n"
    "        if os.path.isfile(_p) and os.access(_p, os.X_OK):\n"
    "            _h = _p\n"
    "            break\n"
    "    if _h is None:\n"
    "        sys.exit(127)\n"
    "    _e = _h\n"
    "elif not (os.path.isfile(_e) and os.access(_e, os.X_OK)):\n"
    "    sys.exit(127)\n"
    "try:\n"
    "    _fe = os.open(" + repr(_SANDBOX_STDERR) + ","
    " os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)\n"
    "except OSError:\n"
    "    sys.exit(127)\n"
    "resource.setrlimit(resource.RLIMIT_NPROC, (" + str(RLIMIT_NPROC) + ", " + str(RLIMIT_NPROC) + "))\n"
    "_c = os.dup(2)\n"
    "os.set_inheritable(_c, False)\n"
    "os.dup2(_fe, 2)\n"
    "os.write(_c, " + repr((BOUNDARY_MARKER + "\n").encode()) + ")\n"
    "_rfd_env = os.environ.get('WELP_RPC_OUT_FD')\n"
    "_pass_fds = (int(_rfd_env),) if _rfd_env and _rfd_env.isdigit() else ()\n"
    "try:\n"
    "    _p = subprocess.Popen(_a, executable=_e, start_new_session=True, pass_fds=_pass_fds)\n"
    "except OSError:\n"
    "    os._exit(126)\n"
    "try:\n"
    "    _rc = _p.wait(timeout=_seconds)\n"
    "except subprocess.TimeoutExpired:\n"
    "    try:\n"
    "        os.killpg(_p.pid, signal.SIGTERM)\n"
    "    except ProcessLookupError:\n"
    "        pass\n"
    "    try:\n"
    "        _p.wait(timeout=_grace)\n"
    "    except subprocess.TimeoutExpired:\n"
    "        try:\n"
    "            os.killpg(_p.pid, signal.SIGKILL)\n"
    "        except ProcessLookupError:\n"
    "            pass\n"
    "        _p.wait()\n"
    "    os.write(_c, " + repr((TIMEOUT_MARKER + "\n").encode()) + ")\n"
    "    os._exit(124)\n"
    "os._exit(128 - _rc if _rc < 0 else _rc)\n"
)


def _record(available, executed=False, reason=None, argv=None, exit_code=None,
            stdout="", stderr="", timed_out=False, extracted=None,
            output_truncated=None):
    out = {"available": bool(available), "executed": bool(executed),
           "exit_code": exit_code, "stdout": stdout, "stderr": stderr,
           "timed_out": bool(timed_out),
           "extracted": extracted or {"found": False, "fence": None,
                                      "detail": "not attempted"}}
    if reason is not None:
        out["reason"] = str(reason)
    if argv is not None:
        out["argv"] = list(argv)
    if output_truncated is not None:
        out["output_truncated"] = output_truncated
    return out


def extract_code(content: str) -> dict:
    """Deterministic fenced-code extraction from a model answer.

    Rule (frozen): prefer the first fenced block explicitly tagged python /
    python3 / py; otherwise, if the answer contains exactly one fenced block,
    use it; otherwise nothing is extracted and the task's format gate fails
    deterministically. The exact rule and chosen fence are recorded so
    offline reconstruction derives identical bytes.
    """
    if not isinstance(content, str):
        return {"found": False, "fence": None, "detail": "no string content"}
    blocks = [(m.group(1).lower(), m.group(2)) for m in _FENCE_RE.finditer(content)]
    if not blocks:
        return {"found": False, "fence": None, "detail": "no fenced code block"}
    for lang, code in blocks:
        if lang in _PYTHON_FENCE_LANGS:
            return {"found": True, "fence": lang or None,
                    "detail": "first python-tagged fence", "code": code}
    if len(blocks) == 1:
        lang, code = blocks[0]
        return {"found": True, "fence": lang or None,
                "detail": "single untagged fence", "code": code}
    return {"found": False, "fence": None,
            "detail": f"{len(blocks)} untagged fenced blocks, no python tag"}


def _safe_relpath(name) -> str:
    if (not isinstance(name, str) or not name or name.startswith("/")
            or ".." in Path(name).parts or Path(name).is_absolute()
            or Path(name).drive or "\x00" in name):
        raise ValueError(f"unsafe sandbox file path: {name!r}")
    return name


def _set_rlimits(timeout_seconds: float) -> None:
    """Pre-exec child limits: the whole bwrap tree inherits these."""
    cpu = int(math.ceil(timeout_seconds)) + RLIMIT_CPU_GRACE_SECONDS
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    resource.setrlimit(resource.RLIMIT_AS,
                       (RLIMIT_ADDRESS_SPACE_BYTES, RLIMIT_ADDRESS_SPACE_BYTES))
    resource.setrlimit(resource.RLIMIT_FSIZE,
                       (RLIMIT_FSIZE_BYTES, RLIMIT_FSIZE_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (RLIMIT_NOFILE, RLIMIT_NOFILE))


def _bwrap_argv(workdir: Path, inner_argv: list[str],
                timeout_seconds: float, *, with_rpc: bool = False) -> list[str]:
    seconds = int(math.ceil(timeout_seconds))
    rpc_env = (["--setenv", "WELP_RPC_OUT_FD", _RPC_OUT_FD_TOKEN] if with_rpc else [])
    return [
        "bwrap",
        "--unshare-all",          # pid, net, ipc, user, uts — no network, no host processes
        "--die-with-parent",
        "--new-session",
        "--clearenv",             # no inherited environment, credentials or tokens
        "--ro-bind", "/usr", "/usr",
        "--ro-bind-try", "/lib", "/lib",
        "--ro-bind-try", "/lib64", "/lib64",
        "--ro-bind-try", "/bin", "/bin",
        "--ro-bind-try", "/sbin", "/sbin",
        "--proc", "/proc",        # fresh procfs of the sandbox pid namespace
        "--dev", "/dev",          # minimal fresh devtmpfs, no host devices
        "--tmpfs", "/tmp",        # disposable scratch; never the host tmp
        # Candidate stderr capture: a bind of the host-opened descriptor (a
        # single inode, exposed at one fixed path) — never a writable host
        # directory, so no sandbox path aliases a host file and the captured
        # stream cannot be replaced by a symlink.
        "--bind-fd", _STDERR_FD_TOKEN, _SANDBOX_STDERR,
        "--chdir", "/work",
        "--ro-bind", str(workdir), "/work",   # candidate/tests: read-only, untouchable
        "--setenv", "PATH", "/usr/bin:/bin",
        "--setenv", "HOME", "/tmp",
        "--setenv", "TMPDIR", "/tmp",
        "--setenv", "PYTHONHASHSEED", "0",          # deterministic run to run
        "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
        "--setenv", "PYTHONUNBUFFERED", "1",
        *rpc_env,
        "--",
        "python3", "-I", "-c", _LAUNCHER,
        str(seconds), str(int(_TIMEOUT_KILL_GRACE_SECONDS)),
        *inner_argv,
    ]


def canonical_argv(argv: list[str], workdir: Path) -> list[str]:
    """Stable-record form of the argv: the random host scratch path is
    redacted to its fixed sandbox mount point so scoring reconstruction is
    deterministic for the same model output. The launch-status descriptor
    number already appears as its fixed placeholder token."""
    return ["/work" if p == str(workdir) else p for p in argv]


def bwrap_usable() -> tuple[bool, str | None]:
    """Cheap presence pre-check; real usability is only ever OBSERVED by
    actually running the boundary (probe / _run_files), never assumed."""
    if shutil.which("bwrap") is None:
        return False, "bwrap executable not found"
    return True, None


def _path_is_within(candidate: Path, root: Path) -> bool:
    try:
        candidate.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def coding_sandbox_readiness(
    *,
    protected_roots: tuple[Path, ...] = (),
) -> tuple[bool, str | None, dict]:
    """Pre-dispatch readiness probe for isolated coding oracle execution (ATT116 Stage A2).

    Verifies BOTH bwrap usability AND actual workspace creation/write/cleanup
    in the resolved scratch directory (never relying solely on permission bits
    or os.access, and never modifying protected source or campaign evidence).
    """
    ws = workspace_root()
    details = {
        "bwrap_path": shutil.which("bwrap"),
        "scratch_root": str(scratch_root()),
        "workspace_root": str(ws),
        "env_welp_scratch_root": os.environ.get("WELP_SCRATCH_ROOT"),
        "probe_created_and_removed": False,
    }
    ok, reason = bwrap_usable()
    if not ok:
        return (
            False,
            f"isolated coding sandbox unavailable ({reason}); install/enable bubblewrap (bwrap)",
            details,
        )

    # Reject symlinks or regular files occupying the configured scratch/workspace path.
    for p in (scratch_root(), ws):
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            continue
        except OSError as exc:
            return (
                False,
                f"coding sandbox scratch path {p} is unreadable ({exc}); "
                "set WELP_SCRATCH_ROOT=/path/to/writable/scratch",
                details,
            )
        if not os.path.isdir(p) or os.path.islink(p):
            return (
                False,
                f"coding sandbox scratch path {p} must be a real writable directory, not a file or symlink; "
                "set WELP_SCRATCH_ROOT=/path/to/writable/scratch",
                details,
            )

    # Never allow scratch workspace inside protected scientific evidence roots.
    for prot in protected_roots:
        if prot is not None and _path_is_within(ws, Path(prot)):
            return (
                False,
                f"coding sandbox workspace {ws} falls inside protected evidence root {prot}; "
                "set WELP_SCRATCH_ROOT=/path/to/writable/scratch outside protected evidence",
                details,
            )

    # Actually prove directory + O_CREAT|O_EXCL|O_NOFOLLOW regular-file write & cleanup.
    probe_dir: Path | None = None
    try:
        ws.mkdir(parents=True, exist_ok=True)
        probe_dir = Path(tempfile.mkdtemp(prefix="preflight-", dir=ws))
        probe_file = probe_dir / "probe.tmp"
        fd = os.open(probe_file, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            os.write(fd, b"welp-sandbox-preflight\n")
            os.lseek(fd, 0, os.SEEK_SET)
            if os.read(fd, 64) != b"welp-sandbox-preflight\n":
                return (
                    False,
                    f"coding sandbox scratch readback failed in {ws}; "
                    "set WELP_SCRATCH_ROOT=/path/to/writable/scratch",
                    details,
                )
        finally:
            os.close(fd)
        probe_file.unlink()
        probe_dir.rmdir()
        probe_dir = None
        details["probe_created_and_removed"] = True
    except OSError as exc:
        if probe_dir is not None:
            shutil.rmtree(probe_dir, ignore_errors=True)
        return (
            False,
            f"coding sandbox scratch workspace {ws} is not writable ({exc}); "
            "when executing from a read-only WELP checkout or release archive, "
            "set WELP_SCRATCH_ROOT=/path/to/writable/scratch",
            details,
        )
    return True, None, details


def _read_capped(fd: int, limit: int = _MAX_CAPTURE_BYTES, *, rewind=True) -> tuple[str, bool]:
    """Read at most ``limit + 1`` bytes, rewinding regular captures only."""
    if rewind:
        os.lseek(fd, 0, os.SEEK_SET)
    chunks: list[bytes] = []
    remaining = limit + 1
    while remaining > 0:
        chunk = os.read(fd, remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    data = b"".join(chunks)
    truncated = len(data) > limit
    return data[:limit].decode("utf-8", errors="replace"), truncated


def _run_files(files: dict[str, str], inner_argv: list[str],
               timeout_seconds: float) -> dict:
    ok, reason = bwrap_usable()
    if not ok:
        return _record(False, reason=reason)
    if (not isinstance(timeout_seconds, (int, float))
            or isinstance(timeout_seconds, bool)
            or not 0 < timeout_seconds <= MAX_TIMEOUT_SECONDS):
        raise ValueError(
            f"timeout_seconds must be in (0, {MAX_TIMEOUT_SECONDS}], got {timeout_seconds!r}")
    ws = workspace_root()
    ws.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="run-", dir=ws))
    capdir = Path(tempfile.mkdtemp(prefix="run-cap-", dir=ws))
    host_timeout = timeout_seconds + _TIMEOUT_KILL_GRACE_SECONDS + _HOST_STARTUP_GRACE_SECONDS
    fd_out = fd_err = ctl_r = ctl_w = None
    try:
        for name, text in files.items():
            target = workdir / _safe_relpath(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        fd_out = os.open(capdir / "stdout",
                         os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        fd_err = os.open(capdir / "stderr",
                         os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        ctl_r, ctl_w = os.pipe()
        argv = _bwrap_argv(workdir, inner_argv, timeout_seconds)
        spawn_argv = [str(fd_err) if p == _STDERR_FD_TOKEN else p for p in argv]
        try:
            proc = subprocess.run(
                spawn_argv, stdin=subprocess.DEVNULL,
                stdout=fd_out, stderr=ctl_w, pass_fds=(fd_err, ctl_w),
                timeout=host_timeout,
                preexec_fn=lambda: _set_rlimits(timeout_seconds),
                start_new_session=True)
        except subprocess.TimeoutExpired:
            return _record(False, reason="bwrap boundary did not terminate within the "
                                         "host-side startup ceiling (integration)")
        os.close(ctl_w)
        ctl_w = None
        control, _ = _read_capped(ctl_r, _MAX_CONTROL_BYTES, rewind=False)
        stdout, stdout_trunc = _read_capped(fd_out)
        stderr, stderr_trunc = _read_capped(fd_err)
        if BOUNDARY_MARKER not in control:
            diagnostic = stderr.strip() or control.strip()
            return _record(
                False, reason="sandbox boundary failed to launch (integration): "
                              f"exit {proc.returncode}: "
                              + diagnostic.strip()[:400])
        timed_out = TIMEOUT_MARKER in control
        return _record(True, executed=True,
                       argv=canonical_argv(argv, workdir),
                       exit_code=proc.returncode, stdout=stdout, stderr=stderr,
                       timed_out=timed_out,
                       output_truncated={"stdout": stdout_trunc, "stderr": stderr_trunc})
    except OSError as exc:
        return _record(False, reason=f"sandbox boundary execution failed: {exc}")
    finally:
        for fd in (ctl_r, ctl_w, fd_out, fd_err):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        shutil.rmtree(workdir, ignore_errors=True)
        shutil.rmtree(capdir, ignore_errors=True)


def _target_module_name(relpath: str, top: str) -> str:
    """Derive Python import module name for a candidate file relative to top."""
    path = Path(relpath)
    if top not in ("", ".", "-"):
        try:
            path = path.relative_to(Path(top))
        except ValueError:
            pass
    parts = list(path.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _run_isolated_oracle(
    candidate_files: dict[str, str],
    trusted_files: dict[str, str],
    target_module: str,
    top_dir: str,
    controller_mode: str,
    controller_args: list[str],
    timeout_seconds: float,
) -> dict:
    """Execute untrusted candidate code inside bwrap while running frozen
    unittest assertions in a separate trusted host controller process."""
    ok, reason = bwrap_usable()
    if not ok:
        return _record(False, reason=reason)
    if (not isinstance(timeout_seconds, (int, float))
            or isinstance(timeout_seconds, bool)
            or not 0 < timeout_seconds <= MAX_TIMEOUT_SECONDS):
        raise ValueError(
            f"timeout_seconds must be in (0, {MAX_TIMEOUT_SECONDS}], got {timeout_seconds!r}")
    ws = workspace_root()
    ws.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="run-", dir=ws))
    trusted_dir = Path(tempfile.mkdtemp(prefix="run-trusted-", dir=ws))
    capdir = Path(tempfile.mkdtemp(prefix="run-cap-", dir=ws))
    host_timeout = timeout_seconds + _TIMEOUT_KILL_GRACE_SECONDS + _HOST_STARTUP_GRACE_SECONDS
    fd_out = fd_err = ctl_r = ctl_w = req_r = req_w = resp_r = resp_w = None
    proc = None
    try:
        for name, text in candidate_files.items():
            target = workdir / _safe_relpath(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        for name, text in trusted_files.items():
            target = trusted_dir / _safe_relpath(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        fd_out = os.open(capdir / "stdout",
                         os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        fd_err = os.open(capdir / "stderr",
                         os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        ctl_r, ctl_w = os.pipe()
        req_r, req_w = os.pipe()
        resp_r, resp_w = os.pipe()
        inner_argv = ["python3", "-I", "-B", _CANDIDATE_WORKER_PATH, target_module, top_dir]
        argv = _bwrap_argv(workdir, inner_argv, timeout_seconds, with_rpc=True)
        replacements = {_STDERR_FD_TOKEN: str(fd_err), _RPC_OUT_FD_TOKEN: str(resp_w)}
        spawn_argv = [replacements.get(p, p) for p in argv]
        proc = subprocess.Popen(
            spawn_argv, stdin=req_r, stdout=fd_out, stderr=ctl_w,
            pass_fds=(fd_err, ctl_w, resp_w),
            preexec_fn=lambda: _set_rlimits(timeout_seconds),
            start_new_session=True)
        os.close(req_r)
        req_r = None
        os.close(resp_w)
        resp_w = None
        os.close(ctl_w)
        ctl_w = None
        ctrl_argv = [
            sys.executable, "-I", "-B", "-c", _TRUSTED_CONTROLLER,
            str(req_w), str(resp_r), str(trusted_dir), target_module,
            controller_mode, *controller_args,
        ]
        try:
            ctrl = subprocess.run(
                ctrl_argv, stdin=subprocess.DEVNULL,
                capture_output=True, text=True,
                pass_fds=(req_w, resp_r), timeout=host_timeout)
        except subprocess.TimeoutExpired:
            ctrl = None
        os.close(req_w)
        req_w = None
        os.close(resp_r)
        resp_r = None
        try:
            rc = proc.wait(timeout=host_timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, 9)
            except OSError:
                pass
            proc.wait()
            return _record(False, reason="bwrap boundary did not terminate within the "
                                         "host-side startup ceiling (integration)")
        control, _ = _read_capped(ctl_r, _MAX_CONTROL_BYTES, rewind=False)
        stdout, stdout_trunc = _read_capped(fd_out)
        stderr, stderr_trunc = _read_capped(fd_err)
        if BOUNDARY_MARKER not in control:
            diagnostic = stderr.strip() or control.strip()
            return _record(
                False, reason="sandbox boundary failed to launch (integration): "
                              f"exit {rc}: " + diagnostic.strip()[:400])
        timed_out = TIMEOUT_MARKER in control
        verdict = None
        if ctrl is not None and ctrl.returncode == 0 and ctrl.stdout.strip():
            try:
                parsed = json.loads(ctrl.stdout)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict) and parsed.get("authority") == "host_isolated_oracle":
                verdict = parsed
        oracle_ok = bool(verdict and verdict.get("ok") is True and not timed_out)
        oracle_rc = 0 if oracle_ok else (rc if rc != 0 else 1)
        out = _record(True, executed=True,
                      argv=canonical_argv(argv, workdir),
                      exit_code=oracle_rc, stdout=stdout, stderr=stderr,
                      timed_out=timed_out,
                      output_truncated={"stdout": stdout_trunc, "stderr": stderr_trunc})
        out["verdict"] = verdict or {"authority": "host_isolated_oracle", "ok": False, "present": False}
        if ctrl is not None and ctrl.stderr:
            out["oracle_stderr"] = ctrl.stderr[:_MAX_CAPTURE_BYTES]
        return out
    except OSError as exc:
        return _record(False, reason=f"sandbox boundary execution failed: {exc}")
    finally:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, 9)
            except OSError:
                pass
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
        for fd in (ctl_r, ctl_w, fd_out, fd_err, req_r, req_w, resp_r, resp_w):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        shutil.rmtree(workdir, ignore_errors=True)
        shutil.rmtree(trusted_dir, ignore_errors=True)
        shutil.rmtree(capdir, ignore_errors=True)


def probe() -> dict:
    """OBSERVED in-sandbox interpreter self-check for integration use only.

    Actually executes the boundary (never just a which() lookup) and reports
    whether the launcher marker appeared and the interpreter ran cleanly.
    Returns the same record shape with available/executed flags and no model
    data.
    """
    return _run_files({}, ["python3", "-c", "print('welp-sandbox-ok')"],
                      min(30, MAX_TIMEOUT_SECONDS))


def execute_probe(check: dict, submission_text: str, *, timeout_seconds: float) -> dict:
    """Run the frozen task oracle against extracted generated code.

    check: the task's frozen check block.
      - kind "python_unittest": writes the extracted code to check["entry"]
        (default solution.py) plus the frozen trusted test module, then runs
        ["python3", "-B", "-m", "unittest", <module>].
      - kind "python_unittest_discover": overlays the extracted code onto the
        frozen repository files at check["target"], then runs check["command"].
    submission_text: the FULL final assistant message; extraction happens
    here so offline reconstruction derives identical bytes.

    The record preserves the exact generated-code/test identities (byte
    content and sha-256 of every file the harness wrote, plus the canonical
    argv) so the report can independently verify the extraction/oracle
    binding without any host execution. It carries no elapsed-time field;
    stdout/stderr are preserved verbatim as evidence (unittest writes its
    result stream — including the final OK — to stderr; the captured
    descriptors are read back verbatim, bounded, and scoring never parses
    their timing lines).
    """
    if not isinstance(check, dict) or check.get("kind") not in (
            "python_unittest", "python_unittest_discover"):
        raise ValueError(f"unsupported sandbox check kind: {check.get('kind')!r}")
    extraction = extract_code(submission_text)
    code = extraction.get("code")
    if not extraction["found"]:
        # Deterministic decisive format failure for the task; the boundary is
        # fine, there is simply nothing admissible to execute.
        return _record(True, executed=False, reason="no admissible code block",
                       extracted=extraction)
    extraction = dict(extraction)
    driver_used = False
    if check["kind"] == "python_unittest":
        entry = _safe_relpath(check.get("entry", "solution.py"))
        module = check.get("module", "test_submission")
        target_mod = _target_module_name(entry, ".")
        candidate_files = {entry: code, "__welp_candidate_worker__.py": _CANDIDATE_WORKER}
        trusted_files = {f"{module}.py": check["tests"]}
        command = ["python3", "-I", "-B", _CANDIDATE_WORKER_PATH, target_mod, "."]
        files = {entry: code, f"{module}.py": check["tests"],
                 "__welp_candidate_worker__.py": _CANDIDATE_WORKER}
        driver_used = True
        record = _run_isolated_oracle(
            candidate_files, trusted_files, target_mod, ".",
            "module", [module], timeout_seconds)
    else:
        repository = dict(check["repository"])
        target = _safe_relpath(check["target"])
        tail = _discover_driver_args(check["command"])
        if tail is not None:
            top_dir = "." if tail[1] == "-" else tail[1]
            target_mod = _target_module_name(target, top_dir)
            trusted_files = {k: v for k, v in repository.items() if k != target}
            candidate_files = {target: code, "__welp_candidate_worker__.py": _CANDIDATE_WORKER}
            # Include package __init__.py markers so dotted candidate imports resolve.
            for k, v in repository.items():
                if k != target and Path(k).name == "__init__.py":
                    candidate_files[k] = v
            command = ["python3", "-I", "-B", _CANDIDATE_WORKER_PATH, target_mod, top_dir]
            files = dict(repository)
            files[target] = code
            files["__welp_candidate_worker__.py"] = _CANDIDATE_WORKER
            driver_used = True
            record = _run_isolated_oracle(
                candidate_files, trusted_files, target_mod, top_dir,
                "discover", tail, timeout_seconds)
        else:
            repository[target] = code
            command = list(check["command"])
            files = repository
            record = _run_files(files, command, timeout_seconds)
    record["extracted"] = extraction
    # Exact harness identities: candidate code, every frozen file, command.
    import hashlib
    record["harness"] = {
        "kind": check["kind"],
        "command": command,
        "boundary_marker": BOUNDARY_MARKER,
        "unittest_driver": UNITTEST_DRIVER_MARKER if driver_used else None,
        "readonly_work": True,
        "entry": entry if check["kind"] == "python_unittest" else None,
        "module": module if check["kind"] == "python_unittest" else None,
        "target": target if check["kind"] == "python_unittest_discover" else None,
        "code_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest(),
        "code": code,
        "files_sha256": {name: hashlib.sha256(text.encode("utf-8")).hexdigest()
                         for name, text in sorted(files.items())},
    }
    return record


def _discover_driver_args(command):
    """Translate a frozen ``python3 -m unittest discover`` command into the
    trusted driver's (start, top-level, pattern) arguments, or None."""
    if not isinstance(command, list):
        return None
    try:
        index = command.index("discover")
    except ValueError:
        return None
    if index < 3 or command[index - 2:index] != ["-m", "unittest"]:
        return None
    tail = command[index + 1:]
    start, top, pattern = ".", "-", "test*.py"
    position = 0
    while position < len(tail):
        option = tail[position]
        if option in ("-s", "--start-directory") and position + 1 < len(tail):
            start = tail[position + 1]
        elif option in ("-t", "--top-level-directory") and position + 1 < len(tail):
            top = tail[position + 1]
        elif option in ("-p", "--pattern") and position + 1 < len(tail):
            pattern = tail[position + 1]
        else:
            return None
        position += 2
    return [start, top, pattern]


def no_code_found(record: dict) -> bool:
    """Whether an execute_probe record is the deterministic decisive
    'no admissible code block' format failure (available boundary, nothing
    executed, extraction exhaustively negative) — a model finding, never an
    integration condition."""
    return bool(record and record.get("available") and not record.get("executed")
                and record.get("reason") == "no admissible code block")


def tests_pass(record: dict) -> bool | None:
    """Deterministic mechanical verdict from an execute_probe record.

    True iff the boundary executed the harness and unittest reported OK with
    exit code 0. unittest writes its result stream to STDERR, so the frozen
    OK marker is searched across the combined captured streams. None means
    the execution itself is not usable as evidence (boundary unavailable,
    never launched, or an exit-code/marker split) — an integration condition
    the caller must map to INVALID, never to a model outcome.

    A record with ``timed_out`` reports False (the harness produced no
    completed OK within its budget); that flag itself is the resource-
    exhaustion fact, and mapping it to the BUDGET outcome — never to a
    semantic FAIL — is owned by the scoring layer, not here.
    """
    if not isinstance(record, dict) or not record.get("available") or not record.get("executed"):
        return None
    if record.get("timed_out"):
        return False
    exit_ok = record.get("exit_code") == 0
    harness = record.get("harness")
    driver = harness.get("unittest_driver") if isinstance(harness, dict) else None
    if driver == UNITTEST_DRIVER_MARKER:
        return _isolated_oracle_verdict(record)
    if driver == UNITTEST_DRIVER_MARKER_V2:
        return _authenticated_unittest_verdict(record, exit_ok)
    if driver == UNITTEST_DRIVER_MARKER_V1:
        return _trusted_unittest_verdict(record, exit_ok)
    combined = "\n".join((record.get("stdout") or "", record.get("stderr") or ""))
    ok_line = re.search(r"^OK\b", combined, re.M)
    if exit_ok != bool(ok_line):
        # unittest keeps exit code and the OK marker in lockstep; a split is
        # a harness/execution defect, not model evidence.
        return None
    return bool(exit_ok and ok_line)


def _isolated_oracle_verdict(record: dict) -> bool | None:
    """Authoritative verdict owned by the process-isolated trusted host controller.

    Candidate stdout, stderr, and exit code never establish a passing verdict.
    Requires a complete controller-owned verdict with all expected frozen tests
    executed and passed.
    """
    verdict = record.get("verdict")
    if not isinstance(verdict, dict) or verdict.get("authority") != "host_isolated_oracle":
        return None
    if verdict.get("present") is False:
        return None
    ran = verdict.get("ran")
    passed = verdict.get("passed")
    expected = verdict.get("expected")
    if (type(ran) is not int or type(passed) is not int or type(expected) is not int
            or type(verdict.get("failures")) is not int
            or type(verdict.get("errors")) is not int
            or type(verdict.get("skipped")) is not int):
        return None
    return bool(
        verdict.get("ok") is True and ran >= max(1, expected) and passed == ran
        and verdict["failures"] == 0 and verdict["errors"] == 0 and verdict["skipped"] == 0
    )


def _authenticated_unittest_verdict(record: dict, exit_ok: bool) -> bool | None:
    """Authoritative verdict from the v2 private host-opened verdict channel.

    Never reads candidate stdout/stderr for pass/fail: requires a nonce-
    authenticated JSON payload written by the frozen driver after completion,
    with intact unittest.TestCase/TestResult machinery and all AST-expected
    frozen tests passing.
    """
    verdict = record.get("verdict")
    if not isinstance(verdict, dict) or verdict.get("authenticated") is not True:
        return None
    if verdict.get("tampered") is True:
        return False
    ran = verdict.get("ran")
    passed = verdict.get("passed")
    expected = verdict.get("expected")
    if (type(ran) is not int or type(passed) is not int or type(expected) is not int
            or type(verdict.get("failures")) is not int
            or type(verdict.get("errors")) is not int
            or type(verdict.get("skipped")) is not int):
        return None
    if (verdict.get("ok") is not True or ran < max(1, expected) or passed != ran
            or verdict["failures"] != 0 or verdict["errors"] != 0 or verdict["skipped"] != 0):
        return False
    if not exit_ok:
        return None
    return True


def _trusted_unittest_verdict(record: dict, exit_ok: bool) -> bool | None:
    """Strict verdict for records created with the frozen unittest driver.

    The sentinel is emitted only after the stdlib runner completes, so a
    candidate that prints OK and exits mid-run cannot forge a pass.
    """
    stdout = record.get("stdout") or ""
    stderr = record.get("stderr") or ""
    sentinels = re.findall(
        r"^WELP-SANDBOX-UNITTEST ran=(\d+) failures=(\d+) errors=(\d+) ok=([01])$",
        stdout, re.M)
    if not sentinels:
        return None
    ran, failures, errors, ok = (int(value) for value in sentinels[-1])
    if ran < 1 or failures or errors or ok != 1:
        return False if not exit_ok or ok == 0 else None
    summary = re.search(r"^Ran (\d+) tests? in ", stderr, re.M)
    ok_line = re.search(r"^OK\b", stderr, re.M)
    if not exit_ok or not summary or int(summary.group(1)) != ran or not ok_line:
        return None
    return True


def main() -> int:  # pragma: no cover - integration helper
    """Sandbox boundary probe; exit 0 iff the boundary executed cleanly."""
    result = probe()
    print(json.dumps(result, sort_keys=True))
    return 0 if result.get("available") and result.get("executed") and result.get("exit_code") == 0 else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
