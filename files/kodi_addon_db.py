#!/usr/bin/env python3
"""Let Kodi create (or migrate) its own add-on database, then stop Kodi.

1. Start Kodi with an empty, temporary data directory.  The one
   `Addons<N>.db` it creates tells us this Kodi's add-on database schema
   version, N.
2. Start Kodi with the real data directory and wait until it has created,
   or migrated an older database into, `Addons<N>.db`.

Kodi is stopped (with everything it started) as soon as the database is
ready.  A database is ready once its `version` table holds N, and its
`installed` table lists Kodi's core add-ons, which `get_kodi_addon.py` needs.
Kodi creates the tables and the `version` row in one transaction, and a
migrated copy keeps its old version until migration commits.  Step 2 is
skipped when the real database is already ready.

Prints JSON: {"schema": N, "database": "<path>", "created": true|false};
"created" is true when step 2 ran, i.e. Kodi created, migrated or completed
the database.
"""

import argparse
import glob
import json
import os
import pathlib
import re
import shlex
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time


# The core add-ons `get_kodi_addon.py` requires to be registered
# (`Manager.KODI_CORE_ADDONS`).
CORE_ADDONS = ("xbmc.addon", "xbmc.python")


def query(path, sql, params=()):
    """Run a read-only query on the database at `path`; None if that fails."""
    uri = pathlib.Path(path).as_uri() + "?mode=ro"
    try:
        db = sqlite3.connect(uri, uri=True, timeout=1)
        try:
            return db.execute(sql, params).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return None


def db_version(path):
    """The schema version recorded in `path`, or None if not (yet) recorded."""
    rows = query(path, "SELECT idVersion FROM version")
    return rows[0][0] if rows else None


def ready_for_install(path, schema):
    """Whether Kodi has fully set up `path` for `get_kodi_addon.py`."""
    if db_version(path) != schema:
        return False
    rows = query(
        path,
        "SELECT COUNT(DISTINCT addonID) FROM installed WHERE addonID IN ({0})".format(
            ", ".join("?" * len(CORE_ADDONS))
        ),
        CORE_ADDONS,
    )
    return bool(rows) and rows[0][0] == len(CORE_ADDONS)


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


def group_alive(pgid):
    """Whether any process other than a zombie is left in process group `pgid`."""
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    if not os.path.isdir("/proc"):
        return True
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open("/proc/{0}/stat".format(entry)) as f:
                stat = f.read()
        except OSError:
            continue
        # Fields after the command name, which is in parentheses and may
        # itself contain spaces or parentheses: state, ppid, pgrp, ...
        fields = stat[stat.rindex(")") + 2 :].split()
        if int(fields[2]) == pgid and fields[0] != "Z":
            return True
    return False


def stop(process, grace=10):
    """Stop Kodi and everything it started, and wait until all have exited.

    Kodi's launcher script runs `kodi.bin` in the background and can exit
    before it does, so wait for the whole process group, not just the
    launcher.
    """
    pgid = process.pid
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            break
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline:
            process.poll()  # reap the launcher once it has exited
            if not group_alive(pgid):
                return
            time.sleep(0.1)
    process.poll()
    if group_alive(pgid):
        sys.exit("Kodi (process group {0}) did not exit after SIGKILL".format(pgid))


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

    created = not ready_for_install(path, schema)
    if created:
        run_kodi_until(
            command,
            data_dir,
            lambda: True if ready_for_install(path, schema) else None,
            args.timeout,
        )

    json.dump({"schema": schema, "database": path, "created": created}, sys.stdout)
    print()


if __name__ == "__main__":
    main()
