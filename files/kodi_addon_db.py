#!/usr/bin/env python3
"""Let Kodi create (or migrate) its own add-on database, then stop Kodi.

1. Start Kodi with an empty, temporary data directory.  The one
   `Addons<N>.db` it creates tells us this Kodi's add-on database schema
   version, N.
2. Start Kodi with the real data directory and wait until it has created,
   or migrated an older database into, `Addons<N>.db`.

Kodi is stopped as soon as the database is ready.  A database is ready once
its `version` table holds N: Kodi creates the tables and that row in one
transaction, and a migrated copy keeps its old version until migration
commits.

Prints JSON: {"schema": N, "database": "<path>", "created": true|false}.
"""

import argparse
import glob
import json
import os
import re
import shlex
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time


def db_version(path):
    """The schema version recorded in `path`, or None if not (yet) recorded."""
    try:
        db = sqlite3.connect("file:{0}?mode=ro".format(path), uri=True, timeout=1)
        try:
            row = db.execute("SELECT idVersion FROM version").fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return None
    return row and row[0]


def run_kodi_until(command, data_dir, ready, timeout):
    """Run Kodi on `data_dir` until `ready()` returns a value; return it."""
    env = dict(os.environ, KODI_DATA=data_dir)
    # Without a display, Kodi sets up its databases and then exits instead of
    # opening a window.  (It may still open one where it can drive the
    # screen directly, e.g. on GBM; it is stopped as soon as `ready()`.)
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)

    with tempfile.TemporaryFile() as output:
        try:
            process = subprocess.Popen(
                command,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as e:
            sys.exit("cannot start Kodi ({0}): {1}".format(shlex.join(command), e))
        try:
            deadline = time.monotonic() + timeout
            while True:
                result = ready()
                if result is not None:
                    return result
                if process.poll() is not None:
                    problem = "Kodi exited with status {0}".format(process.returncode)
                    break
                if time.monotonic() > deadline:
                    problem = "timed out after {0}s".format(timeout)
                    break
                time.sleep(0.2)
        finally:
            stop(process)

        output.seek(0)
        tail = output.read().decode("utf-8", "replace")[-2000:]
        sys.exit(
            "{0} before its add-on database was ready in {1}\n{2}".format(
                problem, data_dir, tail
            )
        )


def stop(process, grace=10):
    """Stop Kodi and anything it started (e.g. a wrapper script's children)."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return
        try:
            process.wait(grace)
            return
        except subprocess.TimeoutExpired:
            pass


def database_dir(data_dir):
    return os.path.join(data_dir, "userdata", "Database")


def detect_schema(command, timeout):
    """Run Kodi on an empty data directory; return its add-on schema version."""
    with tempfile.TemporaryDirectory(prefix="kodi-addon-db-") as scratch:

        def ready():
            for path in glob.glob(os.path.join(database_dir(scratch), "Addons*.db")):
                m = re.fullmatch(r"Addons(\d+)\.db", os.path.basename(path))
                if m and db_version(path) == int(m.group(1)):
                    return int(m.group(1))
            return None

        return run_kodi_until(command, scratch, ready, timeout)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--kodi", required=True, help="command that starts Kodi")
    parser.add_argument("--data-dir", required=True, help="Kodi's data directory")
    parser.add_argument("--timeout", type=float, default=120, help="seconds per Kodi run")
    args = parser.parse_args()

    command = shlex.split(args.kodi)
    data_dir = os.path.abspath(os.path.expanduser(args.data_dir))

    schema = detect_schema(command, args.timeout)
    path = os.path.join(database_dir(data_dir), "Addons{0}.db".format(schema))

    created = db_version(path) != schema
    if created:
        run_kodi_until(
            command,
            data_dir,
            lambda: True if db_version(path) == schema else None,
            args.timeout,
        )

    json.dump({"schema": schema, "database": path, "created": created}, sys.stdout)
    print()


if __name__ == "__main__":
    main()
