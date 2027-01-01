#!/usr/bin/env python3
'''Container entrypoint wrapper for ElectrumX.

Runs electrumx_server and automatically runs electrumx_compact_history if the
server exits due to a 16-bit flush counter overflow:
    struct.error: 'H' format requires 0 <= number <= 65535

Forwards SIGTERM/SIGINT cleanly to the active child process so LevelDB flushes
on container stop/restart.
'''

import os
import signal
import subprocess
import sys
import time

OVERFLOW_MARKER = "'H' format requires 0 <= number <= 65535"
COMPACT_COMPLETE_MARKER = 'History compaction complete'
COMPACT_FAILED_MARKER = 'History compaction terminated abnormally'

# If the server ran at least this long before overflowing again, allow another
# automatic compaction cycle; otherwise fail out to avoid a tight crash loop.
MIN_HEALTHY_UPTIME_SECS = 300

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_SCRIPT = os.path.join(BASE_DIR, 'electrumx_server')
COMPACT_SCRIPT = os.path.join(BASE_DIR, 'electrumx_compact_history')

_child = None
_stop_requested = False


def _handle_signal(signum, _frame):
    global _stop_requested
    _stop_requested = True
    print(f'[entrypoint] received signal {signum}, forwarding to child process', flush=True)
    if _child is not None and _child.poll() is None:
        try:
            _child.send_signal(signum)
        except ProcessLookupError:
            pass


def _run_child(script_path, watch_markers):
    global _child
    env = os.environ.copy()
    env['PYTHONUNBUFFERED'] = '1'
    matched = set()

    _child = subprocess.Popen(
        [sys.executable, script_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    )
    try:
        assert _child.stdout is not None
        for line in _child.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            for marker in watch_markers:
                if marker in line:
                    matched.add(marker)
    finally:
        rc = _child.wait()
        _child = None

    return rc, matched


def main():
    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    compacted_recently = False

    while True:
        start_time = time.monotonic()
        rc, matched = _run_child(SERVER_SCRIPT, (OVERFLOW_MARKER,))
        uptime = time.monotonic() - start_time

        if _stop_requested:
            return 0 if rc in (0, -signal.SIGTERM, -signal.SIGINT) else rc

        if OVERFLOW_MARKER not in matched:
            return rc

        if uptime >= MIN_HEALTHY_UPTIME_SECS:
            compacted_recently = False

        if compacted_recently:
            print(
                '[entrypoint] history overflow occurred again immediately after compaction; '
                'exiting to avoid a crash loop',
                flush=True,
            )
            return 1

        print(
            '[entrypoint] detected history flush counter overflow; '
            'running electrumx_compact_history automatically...',
            flush=True,
        )
        c_rc, c_matched = _run_child(
            COMPACT_SCRIPT,
            (COMPACT_COMPLETE_MARKER, COMPACT_FAILED_MARKER),
        )

        if _stop_requested:
            print(
                '[entrypoint] stopped during compaction; '
                'electrumx_compact_history will resume safely on next start',
                flush=True,
            )
            return 0 if c_rc in (0, -signal.SIGTERM, -signal.SIGINT) else c_rc

        if (
            c_rc == 0
            and COMPACT_COMPLETE_MARKER in c_matched
            and COMPACT_FAILED_MARKER not in c_matched
        ):
            print('[entrypoint] history compaction complete; restarting electrumx_server', flush=True)
            compacted_recently = True
            continue

        print(
            f'[entrypoint] history compaction failed (exit code {c_rc}); exiting',
            flush=True,
        )
        return c_rc if c_rc != 0 else 1


if __name__ == '__main__':
    sys.exit(main())
