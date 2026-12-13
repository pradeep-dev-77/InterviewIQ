"""Runs a candidate's Python function against test cases.

CODE_RUNNER=local   subprocess on this machine (OK for your own laptop, NOT a real sandbox)
CODE_RUNNER=judge0  remote Judge0 server (recommended for any public deployment)
CODE_RUNNER=off     nothing is executed; the AI reviews the code only

Both modes run the SAME single-file script (built by build_script), so results look identical.
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from urllib.parse import urlparse

from config import Config

MARKER = "__RESULTS__"

# Written to be compatible with Python 3.8 (the version many Judge0 servers run).
HARNESS = r'''
import sys, json, io

class _Cap(io.StringIO):
    """Caps what the candidate's print() calls can write, so output floods can't eat memory."""
    def write(self, s):
        if self.tell() < 20000:
            return super().write(s)
        return len(s)

def _eq(a, b):
    num = (int, float)
    if isinstance(a, num) and isinstance(b, num) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(a - b) <= 1e-6 * max(1, abs(b))
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_eq(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a.keys()) == set(b.keys()) and all(_eq(a[k], b[k]) for k in a)
    return a == b

def _main():
    real_out = sys.stdout
    tests = json.loads(TESTS_JSON)
    ns = {"__name__": "solution"}
    sys.stdout = sys.stderr = _Cap()
    try:
        exec(compile(USER_CODE, "solution.py", "exec"), ns)
        if FUNCTION_NAME not in ns or not callable(ns[FUNCTION_NAME]):
            raise NameError("function '" + FUNCTION_NAME + "' is not defined")
        fn = ns[FUNCTION_NAME]
    except BaseException as e:
        sys.stdout = real_out
        print("__RESULTS__" + json.dumps({"fatal": type(e).__name__ + ": " + str(e)[:300]}))
        return
    results = []
    for t in tests:
        sys.stdout = sys.stderr = _Cap()
        item = {"ok": False, "got": None, "error": None}
        try:
            got = json.loads(json.dumps(fn(*t["args"])))
            item["got"] = got
            item["ok"] = _eq(got, t["expected"])
        except BaseException as e:
            item["error"] = type(e).__name__ + ": " + str(e)[:200]
        results.append(item)
    sys.stdout = real_out
    print("__RESULTS__" + json.dumps({"results": results}))

_main()
'''


class RunnerUnavailable(Exception):
    """The execution backend itself failed (not the candidate's code)."""


def build_script(code, function_name, tests):
    return ("USER_CODE = " + repr(code) + "\n"
            "FUNCTION_NAME = " + repr(function_name) + "\n"
            "TESTS_JSON = " + repr(json.dumps(tests)) + "\n" + HARNESS)


def _parse_marker(stdout):
    for line in reversed((stdout or "").splitlines()):
        if line.startswith(MARKER):
            try:
                return json.loads(line[len(MARKER):])
            except json.JSONDecodeError:
                break
    return None


def _run_local(script):
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "run.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(script)
        # Pass only a minimal environment so the candidate's code cannot read API keys / DB passwords.
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "TEMP", "TMP") if k in os.environ}
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "run.py"], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=Config.CODE_TIMEOUT)
        except subprocess.TimeoutExpired:
            return {"fatal": "Time limit exceeded (%ss). Check for an infinite loop or a slow algorithm."
                    % Config.CODE_TIMEOUT}
    parsed = _parse_marker(proc.stdout)
    if parsed is None:
        tail = (proc.stderr or "").strip().splitlines()[-1:] or ["no output"]
        return {"fatal": "Your program crashed: " + tail[0][:200]}
    return parsed


def _urlopen(req, timeout):
    """Bypass ambient HTTP_PROXY for localhost test/Judge0 servers."""
    host = (urlparse(req.full_url).hostname or "").lower()
    if host in ("127.0.0.1", "localhost", "::1"):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def _run_judge0(script):
    if not Config.JUDGE0_URL:
        raise RunnerUnavailable("JUDGE0_URL is not set")
    url = Config.JUDGE0_URL + "/submissions?base64_encoded=false&wait=true"
    headers = {"Content-Type": "application/json"}
    if Config.JUDGE0_KEY:
        headers["X-RapidAPI-Key"] = Config.JUDGE0_KEY
        headers["X-RapidAPI-Host"] = urlparse(Config.JUDGE0_URL).netloc
        headers["X-Auth-Token"] = Config.JUDGE0_KEY
    body = json.dumps({"source_code": script, "language_id": Config.JUDGE0_LANGUAGE_ID}).encode()
    try:
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with _urlopen(req, timeout=Config.CODE_TIMEOUT + 20) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise RunnerUnavailable("Judge0 request failed: %s" % e)

    parsed = _parse_marker(data.get("stdout"))
    if parsed is not None:
        return parsed
    status = (data.get("status") or {}).get("description", "Unknown error")
    detail = (data.get("compile_output") or data.get("stderr") or "").strip().splitlines()[-1:] or [""]
    return {"fatal": "%s %s" % (status, detail[0][:200])}


def run_tests(code, function_name, tests):
    """Returns a dict. Keys:
       ran      False when nothing was executed (runner off/unavailable)
       passed, total, results[], error (candidate's code failed: crash / timeout / missing function)
    """
    mode = Config.CODE_RUNNER
    total = len(tests)
    if mode not in ("local", "judge0"):
        return {"ran": False, "mode": "off", "passed": 0, "total": total, "results": []}

    script = build_script(code, function_name, tests)
    try:
        raw = _run_local(script) if mode == "local" else _run_judge0(script)
    except RunnerUnavailable as e:
        return {"ran": False, "mode": mode, "note": str(e), "passed": 0, "total": total, "results": []}

    if "fatal" in raw:
        return {"ran": True, "mode": mode, "error": raw["fatal"], "passed": 0, "total": total, "results": []}

    results = []
    for i, (test, res) in enumerate(zip(tests, raw.get("results", []))):
        show = i < 2   # first two tests are "examples"; the rest stay hidden
        results.append({
            "index": i + 1, "ok": bool(res.get("ok")), "error": res.get("error"),
            "args": test["args"] if show else None,
            "expected": test["expected"] if show else None,
            "got": res.get("got") if show else None,
        })
    return {"ran": True, "mode": mode, "passed": sum(r["ok"] for r in results),
            "total": total, "results": results}


# ============================================================ Sandboxed multi-language stdio runner
JUDGE0_LANG_IDS = {
    "Python": 71,      # Python 3
    "Java": 62,        # Java (OpenJDK)
    "C++": 54,         # C++ (GCC)
    "JavaScript": 63,  # JavaScript (Node.js)
}

PISTON_SPECS = {
    "Python": {"language": "python", "version": "3.10.0", "filename": "main.py"},
    "Java": {"language": "java", "version": "15.0.2", "filename": "Main.java"},
    "C++": {"language": "c++", "version": "10.2.0", "filename": "main.cpp"},
    "JavaScript": {"language": "javascript", "version": "18.15.0", "filename": "main.js"},
}

DOCKER_IMAGES = {
    "Python": ("python:3.12-slim", "main.py", "python3 -I /work/main.py"),
    "Java": ("eclipse-temurin:21-jdk", "Main.java", "javac /work/Main.java -d /tmp && java -cp /tmp Main"),
    "C++": ("gcc:13", "main.cpp", "g++ -O2 -std=c++17 /work/main.cpp -o /tmp/a.out && /tmp/a.out"),
    "JavaScript": ("node:20-slim", "main.js", "node /work/main.js"),
}


def _timeout_seconds():
    return max(1, min(int(getattr(Config, "CODE_TIMEOUT", 10) or 10), 10))


def _norm_output(text):
    lines = [line.rstrip() for line in (text or "").replace("\r\n", "\n").splitlines()]
    return "\n".join(lines).strip()


def _judge0_stdio_one(code, language, stdin_text):
    if not Config.JUDGE0_URL:
        raise RunnerUnavailable("JUDGE0_URL is not configured for sandboxed code execution.")
    lang_id = JUDGE0_LANG_IDS.get(language)
    if not lang_id:
        raise RunnerUnavailable(f"Unsupported language for Judge0: {language}")

    timeout = _timeout_seconds()
    url = Config.JUDGE0_URL + "/submissions?base64_encoded=false&wait=true"
    headers = {"Content-Type": "application/json"}
    if Config.JUDGE0_KEY:
        headers["X-RapidAPI-Key"] = Config.JUDGE0_KEY
        headers["X-RapidAPI-Host"] = urlparse(Config.JUDGE0_URL).netloc
        headers["X-Auth-Token"] = Config.JUDGE0_KEY

    payload = {
        "source_code": code,
        "language_id": lang_id,
        "stdin": stdin_text,
        "cpu_time_limit": timeout,
        "wall_time_limit": timeout,
    }
    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
        with _urlopen(req, timeout=timeout + 15) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise RunnerUnavailable(f"Judge0 request failed: {e}")

    status_obj = data.get("status") or {}
    status_id = status_obj.get("id")
    status_desc = status_obj.get("description", "")
    compile_out = (data.get("compile_output") or "").strip()
    stderr = (data.get("stderr") or "").strip()
    stdout = data.get("stdout") or ""

    if status_id == 6 or compile_out:
        return {"compile_error": (compile_out or status_desc or "Compilation error")[:1000]}
    if status_id == 5:
        return {"error": f"Time limit exceeded ({timeout}s)"}
    if status_id and status_id != 3:
        msg = stderr or status_desc or "Runtime error"
        return {"error": msg[:400]}
    return {"stdout": stdout, "stderr": stderr[:400]}


def _piston_stdio_one(code, language, stdin_text):
    piston_url = getattr(Config, "PISTON_URL", "")
    if not piston_url:
        raise RunnerUnavailable("PISTON_URL is not configured for sandboxed code execution.")
    spec = PISTON_SPECS.get(language)
    if not spec:
        raise RunnerUnavailable(f"Unsupported language for Piston: {language}")

    timeout = _timeout_seconds()
    headers = {"Content-Type": "application/json"}
    api_key = getattr(Config, "PISTON_API_KEY", "")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload = {
        "language": spec["language"],
        "version": spec["version"],
        "files": [{"name": spec["filename"], "content": code}],
        "stdin": stdin_text,
        "compile_timeout": timeout * 1000,
        "run_timeout": timeout * 1000,
    }
    try:
        req = urllib.request.Request(piston_url, data=json.dumps(payload).encode(), headers=headers, method="POST")
        with _urlopen(req, timeout=timeout + 15) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise RunnerUnavailable(f"Piston API request failed: {e}")

    comp = data.get("compile") or {}
    if comp.get("code") not in (None, 0):
        err = (comp.get("stderr") or comp.get("output") or "Compilation error").strip()
        return {"compile_error": err[:1000]}

    run = data.get("run") or {}
    if run.get("signal") in ("SIGKILL", "SIGXCPU") or "timed out" in (run.get("stderr") or "").lower():
        return {"error": f"Time limit exceeded ({timeout}s)"}
    if run.get("code") not in (None, 0):
        err = (run.get("stderr") or run.get("output") or f"Exited with code {run.get('code')}").strip()
        return {"error": err[:400]}
    return {"stdout": run.get("stdout") or "", "stderr": (run.get("stderr") or "")[:400]}


def _docker_stdio_one(code, language, stdin_text):
    spec = DOCKER_IMAGES.get(language)
    if not spec:
        raise RunnerUnavailable(f"Unsupported language for Docker sandbox: {language}")
    image, filename, cmd = spec
    timeout = _timeout_seconds()

    with tempfile.TemporaryDirectory() as folder:
        src = os.path.join(folder, filename)
        with open(src, "w", encoding="utf-8") as f:
            f.write(code)
        docker_cmd = [
            "docker", "run", "--rm", "-i",
            "--network=none",
            "--cap-drop=ALL",
            "--read-only",
            "--tmpfs", "/tmp:rw,exec,size=64m",
            "--memory=128m",
            "--cpus=0.5",
            "--pids-limit=64",
            "-v", f"{folder}:/work:ro",
            image, "sh", "-c", cmd,
        ]
        try:
            proc = subprocess.run(
                docker_cmd, input=stdin_text, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
            )
        except FileNotFoundError:
            raise RunnerUnavailable("Docker is not installed on this server.")
        except subprocess.TimeoutExpired:
            return {"error": f"Time limit exceeded ({timeout}s)"}

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"Process exited with code {proc.returncode}").strip()
        if "Unable to find image" in err or "Cannot connect to the Docker daemon" in err:
            raise RunnerUnavailable(err[:300])
        return {"error": err[:600]}
    return {"stdout": proc.stdout, "stderr": proc.stderr[:400]}


def run_stdio_tests(code, language, tests, hide_details=False):
    """Execute stdin/stdout tests via a sandboxed runner (judge0 | piston | docker).

    Never executes user code directly on the host. Enforces a 10-second timeout.
    """
    mode = Config.CODE_RUNNER
    total = len(tests)
    if mode == "off":
        return {"ran": False, "mode": "off", "note": "Sandboxed code execution is disabled (CODE_RUNNER=off).",
                "passed": 0, "total": total, "results": []}
    if mode == "local":
        return {"ran": False, "mode": "local",
                "note": "Direct host execution is disabled for multi-language coding rounds. Configure CODE_RUNNER=judge0, piston, or docker.",
                "passed": 0, "total": total, "results": []}
    if mode not in ("judge0", "piston", "docker"):
        return {"ran": False, "mode": mode, "note": f"Unknown CODE_RUNNER '{mode}'.",
                "passed": 0, "total": total, "results": []}

    exec_fn = {"judge0": _judge0_stdio_one, "piston": _piston_stdio_one, "docker": _docker_stdio_one}[mode]
    results = []
    for i, t in enumerate(tests, start=1):
        stdin_text = str(t.get("input") or "")
        expected = _norm_output(str(t.get("expected_output") or ""))
        try:
            out = exec_fn(code, language, stdin_text)
        except RunnerUnavailable as e:
            return {"ran": False, "mode": mode, "note": str(e), "passed": 0, "total": total, "results": []}

        if "compile_error" in out:
            return {"ran": True, "mode": mode, "error": "Compilation Error: " + out["compile_error"],
                    "passed": 0, "total": total, "results": []}

        if "error" in out:
            results.append({
                "index": i,
                "ok": False,
                "error": out["error"],
                "input": None if hide_details else stdin_text,
                "expected": None if hide_details else expected,
                "got": None,
            })
            continue

        actual = _norm_output(out.get("stdout", ""))
        ok = actual == expected
        results.append({
            "index": i,
            "ok": ok,
            "error": None,
            "input": None if hide_details else stdin_text,
            "expected": None if hide_details else expected,
            "got": None if hide_details else actual,
        })

    return {
        "ran": True,
        "mode": mode,
        "passed": sum(1 for r in results if r["ok"]),
        "total": total,
        "results": results,
    }
