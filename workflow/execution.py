"""Bounded JSON subprocess adapters, atomic evidence, and exclusive ownership."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from .ablation import load


def atomic_json(path, value):
    """Replace a complete checkpoint atomically; never leave half-written JSON."""
    # Write the complete JSON to a temporary sibling file. Replacing the destination
    # in one operation publishes the new checkpoint.
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    os.replace(temporary, path)


@contextmanager
def ownership(directory):
    """Hold one OS lock for the writer; process exit releases a stale lock."""
    # Use this as a context manager. The caller gets exclusive write access to the
    # directory while its with block runs.
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / '.lock').open('a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('Another worker owns this output directory') from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _stop_process_group(process):
    """Stop descendants in this invocation's private group, returning cleanup errors."""
    # The adapter PID is also its process-group ID. Target that group so its
    # subprocesses are cleaned up with it.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return None  # The group has already exited.
    except PermissionError as exc:
        if sys.platform == 'darwin':
            # Darwin can return EPERM for a group that has already disappeared.
            # Verify the complete PID/PGID table, not just the direct child's exit.
            try:
                snapshot = subprocess.run(['/bin/ps', '-axo', 'pid=,pgid='],
                    capture_output=True, text=True, timeout=2, check=True)
                rows = [tuple(map(int, line.split())) for line in snapshot.stdout.splitlines() if line.strip()]
                if rows and all(len(row) == 2 and row[1] != process.pid for row in rows):
                    return None
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
        # Some host sandboxes deny group signals. Still stop our direct child,
        # and record that descendant cleanup could not be confirmed.
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
        return str(exc)
    return None


def checker_environment():
    """Keep runtime settings while withholding provider credentials from test code.

    Match the native engine's filtering without importing its optional dependencies.
    This is defense in depth. The adapter must still isolate untrusted programs.
    """
    secret_suffixes = ('_API_KEY', '_API_TOKEN', '_ACCESS_TOKEN', '_SECRET_ACCESS_KEY')
    return {key: value for key, value in os.environ.items()
            if key != 'GOOGLE_APPLICATION_CREDENTIALS' and not key.endswith(secret_suffixes)}


def invoke(command, request, directory, timeout, *, checker=False):
    """Send JSON to a trusted adapter and record the attempt, including interruptions.

    Providers inherit the caller's credentials. Use checker=True for all validation
    and test commands. A successful process exit alone never establishes a pass.
    """
    # Treat a completed directory as cached evidence. Its saved request must match
    # exactly before the result can be reused.
    directory = Path(directory)
    guard = directory.parent / '.aideal_unreconciled_process.json'
    if guard.exists():
        raise RuntimeError(f'Unreconciled process evidence at {guard}; execution blocked')
    if (directory / 'process.json').exists():
        result = load(directory / 'process.json')
        if load(directory / 'request.json') != request:
            raise ValueError('Cached process request changed')
        return result
    # Give each fresh attempt a separate folder so its request and process logs have a
    # stable location.
    directory.mkdir(parents=True, exist_ok=False)
    atomic_json(directory / 'request.json', request)
    started = time.monotonic()
    status, payload = 'adapter_error', None
    cleanup_error, interrupted = None, None
    with (directory / 'stdout.txt').open('w') as stdout, (directory / 'stderr.txt').open('w') as stderr:
        try:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr,
                                       env=checker_environment() if checker else None,
                                       cwd=directory, text=True, start_new_session=True)
        except OSError as exc:
            # A launch failure is adapter infrastructure evidence, just like a
            # nonzero exit; retain it for bounded retries and resource accounting.
            stderr.write(f'{type(exc).__name__}: {exc}\n')
            result = {'status': status, 'returncode': None,
                      'seconds': time.monotonic() - started, 'payload': None,
                      'launch_error': {'type': type(exc).__name__, 'message': str(exc)}}
            atomic_json(directory / 'process.json', result)
            return result
        try:
            process.communicate(json.dumps(request, allow_nan=False), timeout=timeout)
            if process.returncode == 0:
                try:
                    candidate = json.loads((directory / 'stdout.txt').read_text(encoding='utf-8'))
                    if isinstance(candidate, dict):
                        # Python can parse NaN and infinity but our strict evidence
                        # format cannot store them. Preserve raw stdout on failure.
                        json.dumps(candidate, allow_nan=False)
                        payload, status = candidate, 'ok'
                except (ValueError, UnicodeError):
                    pass
        except subprocess.TimeoutExpired:
            status = 'timeout'
            cleanup_error = _stop_process_group(process)
            try:
                process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                cleanup_error = cleanup_error or 'Direct child did not stop after termination'
        except BaseException as exc:
            status, interrupted = 'interrupted', exc
            cleanup_error = _stop_process_group(process)
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                cleanup_error = cleanup_error or 'Direct child did not stop after interruption'
        finally:
            # Nested compilers/debuggers can leave children after adapter failure.
            # Every invocation owns a new process group, so cleanup is scoped.
            final_cleanup = _stop_process_group(process)
            cleanup_error = cleanup_error or final_cleanup
    result = {'status': status, 'returncode': process.returncode,
              'seconds': time.monotonic() - started, 'payload': payload}
    if cleanup_error:
        result.update(status='cleanup_error', payload=None, cleanup_error=cleanup_error)
        atomic_json(guard, {'process_group': process.pid, 'reason': cleanup_error,
                           'attempt': str(directory), 'recorded_epoch': time.time()})
    atomic_json(directory / 'process.json', result)
    if interrupted is not None:
        raise interrupted
    return result


def checked_attempt_directory(parent, prefix, outcome):
    """Reuse a checked result or append an attempt after an interruption."""
    # Ask the caller's checker to interpret saved results. Both a verified pass and a
    # verified failure can be reused.
    completed = sorted(parent.glob(prefix + '*/process.json'))
    checked = [path for path in completed if outcome(load(path)) is not None]
    return checked[-1].parent if checked else next_directory(parent, prefix)


def next_directory(parent, prefix):
    """Never overwrite partial work left by a killed process."""
    # Read numeric suffixes from existing folders and add one to the largest.
    # Incomplete attempts keep their original numbers.
    parent = Path(parent)
    numbers = [int(p.name[len(prefix):]) for p in parent.glob(prefix + '*')
               if p.is_dir() and p.name[len(prefix):].isdigit()]
    return parent / f'{prefix}{max(numbers, default=0) + 1:03d}'
