# pyrefly: ignore [missing-import]
"""Sandboxed code execution for the coding test module.

Runs candidate code inside an isolated, disposable Docker container per
test-case (compilers also run in their own container) with:

- ``--network none``: no inbound or outbound network access.
- ``--read-only``: container root filesystem is read-only.
- ``--user 1000:1000``: non-root uid (the image user is uid 1000 as well).
- ``--memory`` / ``--memory-swap``: hard memory ceiling with no swap.
- ``--cpus`` / ``--pids-limit``: CPU quota and a process-count cap.
- ``--ulimit fsize``: per-file output cap so runaway writes are bounded.
- ``--tmpfs /tmp``: a bounded writable scratch volume for compilers only.

The host environment, secrets, and filesystem are never exposed: the only
mounts are a read-only ``/workspace`` holding the candidate source and a
writable ``/scratch`` holding the test input, the program's output files and
compile artifacts, plus the explicitly crafted ``-e`` variables (none by
default).  Every container is removed after the run (``--rm`` with forced cleanup on failure) and a
strict timeout kills long-running containers.

This module is NOT used by the chatbot, mock interview, or MCQ modules.
"""

import os
import hashlib
import re
from collections import OrderedDict
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_TIME_LIMIT_SECONDS = 5
DEFAULT_MEMORY_LIMIT_MB = 256
MAX_OUTPUT_BYTES = 64 * 1024  # 64 KB per stream
MAX_CODE_LENGTH = 64 * 1024  # 64 KB

Language = Literal["python", "java", "cpp"]

# --- Docker sandbox configuration -----------------------------------------

DOCKER_IMAGE = os.getenv("CODE_RUNNER_IMAGE", "recruito-code-runner:latest")
DOCKERFILE_DIR = (
    Path(__file__).resolve().parent.parent.parent / "docker" / "code-runner"
)
CONTAINER_USER = 1000
CONTAINER_CPUS = float(os.getenv("CODE_RUNNER_CPUS", "1"))
CONTAINER_MAX_PIDS = int(os.getenv("CODE_RUNNER_MAX_PIDS", "256"))
CONTAINER_TMPFS_SIZE = os.getenv("CODE_RUNNER_TMPFS", "128m")
CONTAINER_OUTPUT_LIMIT_MB = int(
    os.getenv("CODE_RUNNER_OUTPUT_LIMIT_MB", "64")
)
AUTO_BUILD_IMAGE = os.getenv("CODE_RUNNER_AUTO_BUILD", "1").lower() not in (
    "0",
    "false",
    "no",
)

# A worker inside a container shares files with the sandboxes through this named volume,
# because Docker resolves bind mounts on its own host. Unset: plain host folders.
EXCHANGE_VOLUME = os.getenv("CODE_RUNNER_VOLUME", "")
EXCHANGE_DIR = os.getenv("CODE_RUNNER_EXCHANGE", "/exchange")
# On a server the API has no access to Docker. It asks app/execution/runner.py at this address. Unset: run here.
RUNNER_URL = os.getenv("CODE_RUNNER_URL", "").strip().rstrip("/")
# Marks our own sandboxes, so that a cleanup never touches another container.
SANDBOX_LABEL = "recruito.sandbox"
SANDBOX_GROUP = re.sub(r"[^A-Za-z0-9_.-]", "", os.getenv("CODE_RUNNER_GROUP", "local")) or "local"
MAX_SCRATCH_MB = 256
MAX_SCRATCH_FILES = 2000

_CREATE_TIMEOUT = 30
_CLI_TIMEOUT = 60
_BUILD_TIMEOUT = 600

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class TestCaseResult:
    case_index: int
    passed: bool
    status: str  # passed | wrong_answer | runtime_error | timeout | compile_error
    stdout: str = ""
    stderr: str = ""
    time_ms: int = 0
    exit_code: Optional[int] = None


@dataclass
class ExecutionResult:
    compile_error: bool = False
    compile_stderr: str = ""
    test_results: List[TestCaseResult] = field(default_factory=list)
    total_time_ms: int = 0
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def validate_code(code: str, language: str) -> None:
    """Raise ``ValueError`` if the code is empty, too long, or unsupported."""
    if not code or not code.strip():
        raise ValueError("Code cannot be empty")
    if len(code) > MAX_CODE_LENGTH:
        raise ValueError(
            f"Code exceeds maximum length of {MAX_CODE_LENGTH:,} characters"
        )
    if language not in ("python", "java", "cpp"):
        raise ValueError(f"Unsupported language: {language}")


def normalize_output(text: str) -> str:
    """Normalize output for comparison: strip trailing whitespace per line,
    normalize line endings, and remove trailing blank lines."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [line.rstrip() for line in lines]
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def _truncate(text: str, max_bytes: int = MAX_OUTPUT_BYTES) -> str:
    """Truncate output to *max_bytes* and append a marker."""
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text
    return (
        encoded[:max_bytes].decode("utf-8", errors="replace")
        + "\n[output truncated]"
    )


# ---------------------------------------------------------------------------
# Docker sandbox runner
# ---------------------------------------------------------------------------

_CREATE_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class SandboxUnavailableError(RuntimeError):
    """Raised when the Docker sandbox cannot be used at all."""


# Lazily cached (thread-safe) sandbox readiness so the common path does not
# pay the docker CLI + image-inspect round trip on every execution.
_env_lock = threading.Lock()
_build_lock = threading.Lock()
_env_checked = False
_env_ready = False
_env_error = ""
_image_id = None


def _run_cli(
    args: List[str], timeout: float = _CLI_TIMEOUT
) -> Tuple[int, str, str]:
    """Run a ``docker`` CLI command.  Returns ``(returncode, stdout, stderr)``."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=_CREATE_FLAGS,
        )
        return proc.returncode, (proc.stdout or "").strip(), (
            proc.stderr or ""
        ).strip()
    except OSError as exc:
        return -1, "", str(exc)
    except subprocess.TimeoutExpired:
        return -1, "", f"docker command timed out after {timeout:g}s"


def _check_docker() -> None:
    if shutil.which("docker") is None:
        raise SandboxUnavailableError("docker CLI not found on PATH")
    rc, _, err = _run_cli(
        ["docker", "version", "--format", "{{.Server.Version}}"]
    )
    if rc != 0:
        raise SandboxUnavailableError(
            f"docker daemon unreachable: {(err or 'no output')[:200]}"
        )


def _ensure_image() -> None:
    global _image_id
    rc, digest, _ = _run_cli(["docker", "image", "inspect", "--format", "{{.Id}}", DOCKER_IMAGE])
    _image_id = digest if not rc and re.fullmatch(r"sha256:[a-f0-9]{64}", digest) else None
    if rc == 0:
        return
    if not AUTO_BUILD_IMAGE:
        raise SandboxUnavailableError(
            f"runner image {DOCKER_IMAGE!r} is not present"
        )
    if not (DOCKERFILE_DIR / "Dockerfile").is_file():
        raise SandboxUnavailableError(
            f"runner Dockerfile not found at {DOCKERFILE_DIR}"
        )
    rc, _, err = _run_cli(
        ["docker", "build", "-t", DOCKER_IMAGE, str(DOCKERFILE_DIR)],
        timeout=_BUILD_TIMEOUT,
    )
    if rc != 0:
        raise SandboxUnavailableError(
            f"could not build runner image {DOCKER_IMAGE!r}: "
            f"{(err or 'no output')[-300:]}"
        )


def _ensure_environment(*, refresh: bool = False) -> None:
    """Verify the docker CLI/daemon and runner image are ready (once)."""
    global _env_checked, _env_ready, _env_error
    with _env_lock:
        if _env_checked and not refresh:
            if _env_ready:
                return
            raise SandboxUnavailableError(_env_error or "sandbox unavailable")

    with _build_lock:
        with _env_lock:
            if _env_checked and not refresh:
                if _env_ready:
                    return
                raise SandboxUnavailableError(_env_error or "sandbox unavailable")
        try:
            _check_docker()
            _ensure_image()
        except SandboxUnavailableError as exc:
            with _env_lock:
                _env_checked = False  # Retry after Docker starts.
                _env_ready = False
                _env_error = str(exc)
            raise
        with _env_lock:
            _env_checked = True
            _env_ready = True


def prepare_code_runner() -> None:
    """Confirm the daemon and image are ready before starting a timed paper."""
    if RUNNER_URL:
        _ask_runner("GET", "/ready", 90)
        return
    _ensure_environment(refresh=True)


def _ask_runner(method: str, path: str, timeout: float, body: Optional[dict] = None) -> dict:
    import httpx

    headers = {"Authorization": "Bearer " + os.getenv("CODE_RUNNER_TOKEN", "")}
    try:
        answer = httpx.request(method, RUNNER_URL + path, json=body, headers=headers,
                               timeout=httpx.Timeout(timeout, connect=5), trust_env=False)
        answer.raise_for_status()
        return answer.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SandboxUnavailableError(f"Code runner did not answer: {type(exc).__name__}") from None


def _set_dir_permissions(path: str, mode: int) -> None:
    """Best-effort open permissions so the container's non-root user can
    read/execute the workspace and write to the scratch dir, regardless of
    the host umask."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _clear_output_files(scratch_dir: str) -> None:
    for name in ("stdout.txt", "stderr.txt", "input.txt"):
        path = os.path.join(scratch_dir, name)
        try:
            os.remove(path)
        except OSError:
            pass


def _read_capped_file(path: str, max_bytes: int = MAX_OUTPUT_BYTES) -> str:
    """Read at most ``max_bytes + 1`` bytes from *path* and truncate."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(max_bytes + 1)
    except OSError:
        return ""
    return _truncate(data.decode("utf-8", errors="replace"), max_bytes)


def _mounts(workspace_dir: str, scratch_dir: str) -> List[str]:
    """Only this job's two folders are visible in the container."""
    if not EXCHANGE_VOLUME:
        return ["-v", f"{workspace_dir}:/workspace:ro", "-v", f"{scratch_dir}:/scratch"]
    args = []
    for path, target, extra in ((workspace_dir, "/workspace", ",readonly"), (scratch_dir, "/scratch", "")):
        part = Path(path).relative_to(EXCHANGE_DIR).as_posix()
        args += ["--mount", f"type=volume,src={EXCHANGE_VOLUME},dst={target},volume-subpath={part}{extra}"]
    return args


def _overfull(folder: str) -> bool:
    """The file size limit is per file, so many files could still fill the disk."""
    size = count = 0
    pending = [folder]
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    count += 1
                    if count > MAX_SCRATCH_FILES:
                        return True
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)
                    else:
                        size += entry.stat(follow_symlinks=False).st_size
        except OSError:
            continue
        if size > MAX_SCRATCH_MB * 1024 * 1024:
            return True
    return False


def _wait(proc, scratch_dir: str, timeout: float):
    """Wait for the container and stop it when it writes too much. Returns (stdout, stderr, too much)."""
    end = time.monotonic() + timeout
    while True:
        left = end - time.monotonic()
        try:
            return (*proc.communicate(timeout=max(0.01, min(0.25, left))), False)
        except subprocess.TimeoutExpired:
            if left <= 0.25:
                raise
            if _overfull(scratch_dir):
                return b"", b"", True


def sweep_sandboxes(older_seconds: int = 900) -> int:
    """Remove sandboxes that a killed worker of this group left behind."""
    rc, out, _ = _run_cli(["docker", "ps", "-a", "--no-trunc", "--filter", f"label={SANDBOX_LABEL}={SANDBOX_GROUP}",
                           "--format", '{{.ID}} {{.Label "recruito.started"}}'])
    removed = 0
    for line in out.splitlines() if rc == 0 else []:
        name, _, started = line.partition(" ")
        if started.isdigit() and time.time() - int(started) > older_seconds:
            removed += _run_cli(["docker", "rm", "-f", name], timeout=_CREATE_TIMEOUT)[0] == 0
    return removed


def _docker_exec(
    command: str,
    workspace_dir: str,
    scratch_dir: str,
    memory_limit_mb: int,
    timeout: float,
    env: Optional[Dict[str, str]] = None,
) -> Tuple[str, str, int, int, bool]:
    """Run *command* inside one disposable, hardened container.

    Returns ``(stdout, stderr, returncode, time_ms, timed_out)``. The
    container is auto-removed on exit, with forced cleanup on
    timeout and on setup failures.
    """
    _ensure_environment()
    name = f"recruito-{os.getpid()}-{uuid.uuid4().hex[:8]}"

    memory_limit_mb = max(32, int(memory_limit_mb))
    output_limit_bytes = CONTAINER_OUTPUT_LIMIT_MB * 1024 * 1024

    # Avoid an extra CLI process per case. For short limits keep setup
    # outside the execution deadline so Docker creation cannot use it up.
    separate_create = timeout < 3
    create_args: List[str] = [
        "docker",
        "create" if separate_create else "run",
        "--name",
        name,
        "--rm",
        "--pull", "never",
        "--log-driver", "none",
        "--network",
        "none",
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--label", f"{SANDBOX_LABEL}={SANDBOX_GROUP}",
        "--label", f"recruito.started={int(time.time())}",
        "--user",
        f"{CONTAINER_USER}:{CONTAINER_USER}",
        "--memory",
        f"{memory_limit_mb}m",
        "--memory-swap",
        f"{memory_limit_mb}m",
        "--cpus",
        f"{CONTAINER_CPUS:g}",
        "--pids-limit",
        str(CONTAINER_MAX_PIDS),
        "--ulimit",
        f"fsize={output_limit_bytes}:{output_limit_bytes}",
        "--tmpfs",
        f"/tmp:rw,size={CONTAINER_TMPFS_SIZE},mode=1777",
        *_mounts(workspace_dir, scratch_dir),
    ]
    for key, value in (env or {}).items():
        create_args.extend(["-e", f"{key}={value}"])
    create_args.append(_image_id or DOCKER_IMAGE)
    # Keep startup outside the program deadline, with an outer CLI watchdog.
    if not separate_create:
        create_args.extend(["timeout", "--verbose", "--kill-after=0.25", str(float(timeout))])
    create_args.extend(["sh", "-c", "exec " + command])

    launch = create_args
    if separate_create:
        rc, _, _ = _run_cli(create_args, timeout=_CREATE_TIMEOUT)
        if rc != 0:
            _run_cli(["docker", "rm", "-f", name], timeout=_CREATE_TIMEOUT)
            return "", "Sandbox unavailable", -1, 0, False
        launch = ["docker", "start", "-a", name]

    start = time.monotonic()
    attach_out = b""
    attach_err = b""
    completed = False
    try:
        try:
            proc = subprocess.Popen(
                launch,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=_CREATE_FLAGS,
            )
            try:
                attach_out, attach_err, flooded = _wait(proc, scratch_dir, timeout if separate_create else timeout + 10)
                if flooded:
                    _run_cli(["docker", "kill", name], timeout=_CREATE_TIMEOUT)
                    proc.kill()
                    proc.wait()
                    return "", "Output limit exceeded", 153, int((time.monotonic() - start) * 1000), False
                completed = proc.returncode == 0
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                _run_cli(["docker", "kill", name], timeout=_CREATE_TIMEOUT)
                elapsed = int((time.monotonic() - start) * 1000)
                if not separate_create:
                    return "", "Sandbox watchdog expired", -1, elapsed, False
                return "", "Time limit exceeded", -1, elapsed, True
        except OSError as exc:
            elapsed = int((time.monotonic() - start) * 1000)
            return "", "Sandbox unavailable", -1, elapsed, False
    finally:
        if not completed:
            _run_cli(["docker", "rm", "-f", name], timeout=_CREATE_TIMEOUT)

    elapsed = int((time.monotonic() - start) * 1000)

    if not separate_create and proc.returncode in (124, 137) and b"timeout: sending signal" in attach_err:
        return "", "Time limit exceeded", -1, elapsed, True
    stdout = _read_capped_file(os.path.join(scratch_dir, "stdout.txt"))
    stderr = _read_capped_file(os.path.join(scratch_dir, "stderr.txt"))
    if proc.returncode and attach_err and not os.path.exists(os.path.join(scratch_dir, "stderr.txt")):
        return "", "Sandbox unavailable", -1, elapsed, False
    if not stdout and attach_out:
        stdout = _truncate(attach_out.decode("utf-8", errors="replace"))
    if not stderr and attach_err:
        stderr = _truncate(attach_err.decode("utf-8", errors="replace"))
    return stdout, stderr, proc.returncode, elapsed, False


def _run_container_case(
    command: str,
    input_text: str,
    workspace_dir: str,
    scratch_dir: str,
    memory_limit_mb: int,
    time_limit: float,
) -> Tuple[str, str, int, int, bool]:
    """Stage the test input, clear stale output, and run one test case."""
    _clear_output_files(scratch_dir)
    with open(
        os.path.join(scratch_dir, "input.txt"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as fh:
        fh.write(input_text)
    return _docker_exec(
        command, workspace_dir, scratch_dir, memory_limit_mb, time_limit
    )


# ---------------------------------------------------------------------------
# Language-specific compile / run (inside containers)
# ---------------------------------------------------------------------------


def _jvm_heap_mb(memory_limit_mb: int) -> int:
    return max(64, min(128, memory_limit_mb // 2))


# Cache only pristine compiler output, before the program is ever executed.
# Process-local, at most 64 x 512 KiB. No case inputs, outputs or verdicts.
_builds = OrderedDict()
_builds_lock = threading.Lock()
_BUILD_TTL = 300
_MAX_ARTIFACT = 512 * 1024


def _artifact(language, scratch):
    root = Path(scratch)
    if language == "java":
        classes = root / "classes"
        if classes.is_symlink() or getattr(classes, "is_junction", lambda: False)():
            return None
        files = list(classes.iterdir())
        if not 1 <= len(files) <= 64 or not any(p.name == "Main.class" for p in files):
            return None
        if any(not re.fullmatch(r"[A-Za-z0-9_$]+\.class", p.name) for p in files):
            return None
    else:
        files = [root / "solution"]
    result = []
    remaining = _MAX_ARTIFACT
    for path in files:
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
            return None
        with path.open("rb") as f:
            data = f.read(remaining + 1)
        remaining -= len(data)
        if not data or remaining < 0:
            return None
        result.append((path.name, data))
    return tuple(result)


def _build(language, code, workspace, scratch, memory, scope):
    compiler = _compile_java if language == "java" else _compile_cpp
    # Compilers have a separate bounded setup budget, independent of the
    # problem's runtime limit. A stalled toolchain is not a syntax verdict.
    if scope is None or not _image_id:
        return compiler(workspace, scratch, memory, 15)
    key = (scope, language, _image_id, memory, hashlib.sha256(code.encode()).digest())
    with _builds_lock:
        now = time.monotonic()
        while _builds and next(iter(_builds.values()))[0] <= now:
            _builds.popitem(last=False)
        hit = _builds.get(key)
    if hit:
        dest = Path(scratch)
        if language == "java":
            dest = dest / "classes"
            dest.mkdir()
            _set_dir_permissions(str(dest), 0o755)
        for filename, contents in hit[1]:
            path = dest / filename
            path.write_bytes(contents)
            path.chmod(0o755 if language == "cpp" else 0o644)
        return True, "", 0
    verdict = compiler(workspace, scratch, memory, 15)
    if verdict[0]:
        try:
            artifact = _artifact(language, scratch)
        except OSError:
            artifact = None
        if artifact:
            with _builds_lock:
                _builds.pop(key, None)
                _builds[key] = (time.monotonic()+_BUILD_TTL, artifact)
                while len(_builds) > 64:
                    _builds.popitem(last=False)
    return verdict


def _compile_result(rc, stderr, elapsed, timed_out):
    if timed_out or rc in (-1, 125, 126, 127, 137) or (rc and not stderr.strip()):
        raise SandboxUnavailableError("Compiler timeout or infrastructure failure")
    return rc == 0, _truncate(stderr), elapsed


def _compile_cpp(
    workspace_dir: str,
    scratch_dir: str,
    memory_limit_mb: int,
    timeout: float,
) -> Tuple[bool, str, int]:
    """Compile C++ in a container.  Returns ``(success, stderr, time_ms)``."""
    command = (
        "g++ -std=c++17 -O2 -o /scratch/solution /workspace/solution.cpp "
        "> /scratch/stdout.txt 2> /scratch/stderr.txt"
    )
    _clear_output_files(scratch_dir)
    stdout, stderr, rc, time_ms, timed_out = _docker_exec(
        command, workspace_dir, scratch_dir, memory_limit_mb, timeout
    )
    return _compile_result(rc, stderr, time_ms, timed_out)


def _compile_java(
    workspace_dir: str,
    scratch_dir: str,
    memory_limit_mb: int,
    timeout: float,
) -> Tuple[bool, str, int]:
    """Compile Java in a container.  Returns ``(success, stderr, time_ms)``."""
    heap = _jvm_heap_mb(memory_limit_mb)
    command = (
        f"javac -J-Xmx{heap}m -J-XX:TieredStopAtLevel=1 -J-XX:+UseSerialGC -d /scratch/classes /workspace/Main.java "
        "> /scratch/stdout.txt 2> /scratch/stderr.txt"
    )
    _clear_output_files(scratch_dir)
    stdout, stderr, rc, time_ms, timed_out = _docker_exec(
        command, workspace_dir, scratch_dir, memory_limit_mb, timeout
    )
    return _compile_result(rc, stderr, time_ms, timed_out)


def _run_python(
    test_cases: List[Dict[str, Any]],
    workspace_dir: str,
    scratch_dir: str,
    memory_limit_mb: int,
    time_limit: float,
    result: ExecutionResult,
    progress=None,
) -> None:
    command = (
        "python3 -u -B -I /workspace/solution.py "
        "< /scratch/input.txt > /scratch/stdout.txt 2> /scratch/stderr.txt"
    )
    for i, tc in enumerate(test_cases):
        if progress:
            progress("running", i, len(test_cases))
        stdout, stderr, rc, time_ms, timed_out = _run_container_case(
            command,
            tc.get("input", ""),
            workspace_dir,
            scratch_dir,
            memory_limit_mb,
            time_limit,
        )
        if timed_out:
            result.test_results.append(
                TestCaseResult(
                    case_index=i,
                    passed=False,
                    status="timeout",
                    stderr="Time limit exceeded",
                    time_ms=time_ms,
                )
            )
            continue
        if rc == -1:
            result.error = "Sandbox unavailable"
            return
        if rc != 0:
            result.test_results.append(
                TestCaseResult(
                    case_index=i,
                    passed=False,
                    status="runtime_error",
                    stdout=_truncate(stdout),
                    stderr=_truncate(stderr),
                    time_ms=time_ms,
                    exit_code=rc,
                )
            )
            continue
        expected = normalize_output(tc.get("expected", ""))
        actual = normalize_output(stdout)
        passed = actual == expected
        result.test_results.append(
            TestCaseResult(
                case_index=i,
                passed=passed,
                status="passed" if passed else "wrong_answer",
                stdout=_truncate(stdout),
                stderr=_truncate(stderr),
                time_ms=time_ms,
                exit_code=rc,
            )
        )


def _run_compiled(
    command: str,
    test_cases: List[Dict[str, Any]],
    workspace_dir: str,
    scratch_dir: str,
    memory_limit_mb: int,
    time_limit: float,
    result: ExecutionResult,
    progress=None,
) -> None:
    """Shared runner for Java / C++ after successful compilation."""
    for i, tc in enumerate(test_cases):
        if progress:
            progress("running", i, len(test_cases))
        stdout, stderr, rc, time_ms, timed_out = _run_container_case(
            command,
            tc.get("input", ""),
            workspace_dir,
            scratch_dir,
            memory_limit_mb,
            time_limit,
        )
        if timed_out:
            result.test_results.append(
                TestCaseResult(
                    case_index=i,
                    passed=False,
                    status="timeout",
                    stderr="Time limit exceeded",
                    time_ms=time_ms,
                )
            )
            continue
        if rc == -1:
            result.error = "Sandbox unavailable"
            return
        if rc != 0:
            result.test_results.append(
                TestCaseResult(
                    case_index=i,
                    passed=False,
                    status="runtime_error",
                    stdout=_truncate(stdout),
                    stderr=_truncate(stderr),
                    time_ms=time_ms,
                    exit_code=rc,
                )
            )
            continue
        expected = normalize_output(tc.get("expected", ""))
        actual = normalize_output(stdout)
        passed = actual == expected
        result.test_results.append(
            TestCaseResult(
                case_index=i,
                passed=passed,
                status="passed" if passed else "wrong_answer",
                stdout=_truncate(stdout),
                stderr=_truncate(stderr),
                time_ms=time_ms,
                exit_code=rc,
            )
        )


# ---------------------------------------------------------------------------
# Main executor
# ---------------------------------------------------------------------------


def _prepare_workdirs(node: str) -> Tuple[str, str]:
    workspace = os.path.join(node, "workspace")
    scratch = os.path.join(node, "scratch")
    os.makedirs(workspace, exist_ok=True)
    os.makedirs(scratch, exist_ok=True)
    _set_dir_permissions(workspace, 0o755)
    _set_dir_permissions(scratch, 0o777)
    return workspace, scratch


def _write_source(workspace_dir: str, filename: str, code: str) -> str:
    path = os.path.join(workspace_dir, filename)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(code)
    return path


def _sandbox_failure_result(
    test_cases: List[Dict[str, Any]], reason: str
) -> ExecutionResult:
    result = ExecutionResult()
    result.error = reason
    result.test_results = [
        TestCaseResult(
            case_index=i,
            passed=False,
            status="runtime_error",
            stderr=f"Sandbox unavailable: {reason}",
        )
        for i in range(len(test_cases))
    ]
    return result


def execute_code(
    language: str,
    code: str,
    test_cases: List[Dict[str, Any]],
    time_limit: float = DEFAULT_TIME_LIMIT_SECONDS,
    memory_limit_mb: int = DEFAULT_MEMORY_LIMIT_MB,
    *, build_scope: tuple[int, int, int] | None = None,
    progress=None,
) -> ExecutionResult:
    """Execute candidate *code* in *language* against *test_cases* inside an
    isolated Docker sandbox.

    Each test-case dict must have ``"input"`` and ``"expected"`` string keys.
    Returns an ``ExecutionResult`` with per-case pass/fail details.

    ``progress(stage, done, total)`` is called before each step. It may raise
    to stop: the workspace is removed and nothing is returned.
    """
    validate_code(code, language)
    result = ExecutionResult()

    if not test_cases:
        return result

    if RUNNER_URL:
        try:
            data = _ask_runner("POST", "/run", 150 + len(test_cases) * (time_limit + 5), dict(
                language=language, code=code, time_limit=time_limit, memory=memory_limit_mb,
                cases=[dict(input=c["input"], expected=c["expected"]) for c in test_cases]))
        except SandboxUnavailableError as exc:
            return _sandbox_failure_result(test_cases, str(exc))
        return ExecutionResult(**{**data, "test_results": [TestCaseResult(**r) for r in data["test_results"]]})

    try:
        _ensure_environment()
    except SandboxUnavailableError as exc:
        return _sandbox_failure_result(test_cases, str(exc))

    with tempfile.TemporaryDirectory(prefix="recruito_code_", dir=EXCHANGE_DIR if EXCHANGE_VOLUME else None) as tmp_base:
        workspace_dir, scratch_dir = _prepare_workdirs(tmp_base)
        if progress and language != "python":
            progress("compiling", 0, len(test_cases))

        # ------------------------------------------------------------------
        # Python
        # ------------------------------------------------------------------
        if language == "python":
            _write_source(workspace_dir, "solution.py", code)
            _run_python(
                test_cases,
                workspace_dir,
                scratch_dir,
                memory_limit_mb,
                time_limit,
                result,
                progress,
            )

        # ------------------------------------------------------------------
        # Java
        # ------------------------------------------------------------------
        elif language == "java":
            _write_source(workspace_dir, "Main.java", code)
            try:
                compile_ok, compile_err, _ = _build(
                    language, code, workspace_dir, scratch_dir, memory_limit_mb, build_scope
                )
            except (SandboxUnavailableError, OSError) as exc:
                return _sandbox_failure_result(test_cases, "Compiler unavailable")
            if not compile_ok:
                result.compile_error = True
                result.compile_stderr = compile_err
                result.test_results = [
                    TestCaseResult(
                        case_index=i,
                        passed=False,
                        status="compile_error",
                        stderr=compile_err,
                    )
                    for i in range(len(test_cases))
                ]
                return result

            heap = _jvm_heap_mb(memory_limit_mb)
            command = (
                f"java -Xmx{heap}m -XX:+UseSerialGC -cp /scratch/classes Main "
                "< /scratch/input.txt > /scratch/stdout.txt 2> /scratch/stderr.txt"
            )
            _run_compiled(
                command,
                test_cases,
                workspace_dir,
                scratch_dir,
                memory_limit_mb,
                time_limit,
                result,
                progress,
            )

        # ------------------------------------------------------------------
        # C++
        # ------------------------------------------------------------------
        elif language == "cpp":
            _write_source(workspace_dir, "solution.cpp", code)
            try:
                compile_ok, compile_err, _ = _build(
                    language, code, workspace_dir, scratch_dir, memory_limit_mb, build_scope
                )
            except (SandboxUnavailableError, OSError) as exc:
                return _sandbox_failure_result(test_cases, "Compiler unavailable")
            if not compile_ok:
                result.compile_error = True
                result.compile_stderr = compile_err
                result.test_results = [
                    TestCaseResult(
                        case_index=i,
                        passed=False,
                        status="compile_error",
                        stderr=compile_err,
                    )
                    for i in range(len(test_cases))
                ]
                return result

            _run_compiled(
                "/scratch/solution"
                " < /scratch/input.txt > /scratch/stdout.txt 2> /scratch/stderr.txt",
                test_cases,
                workspace_dir,
                scratch_dir,
                memory_limit_mb,
                time_limit,
                result,
                progress,
            )

    if result.error:
        return _sandbox_failure_result(test_cases, result.error)
    if result.test_results:
        result.total_time_ms = sum(r.time_ms for r in result.test_results)
    return result