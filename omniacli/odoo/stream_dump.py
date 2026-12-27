# Copyright (C) 2026 OmniaSolutions S.n.c di Boscolo Matteo & C
# SPDX-License-Identifier: AGPL-3.0-or-later
"""odoo db dump of a zip (Odoo 16 and later) written to the output as it is
made, without the copy of the filestore: run by the compose helper in the
Odoo container, with its python3, the text in OMNIACLI_STREAM_DUMP:

    python3 -c "$OMNIACLI_STREAM_DUMP" <database> [--no-filestore]

Odoo's dump_db copies the whole filestore into a temporary folder, puts the
zip of it in another temporary file, and only then is the zip sent out: a
backup needed twice the filestore free on the instance's disk (allnow on
185-131-214-224, 16/12/2026: 45 GB of filestore, «No space left on device»
with 75 GB free). Here nothing is written in the container: the same zip
(dump.sql of pg_dump --no-owner, manifest.json of dump_db_manifest, the
filestore under filestore/, deflated as osutil.zip_dir does) goes to the
output entry by entry, and the helper's caller writes it where the backups go.

The database is dumped first, the filestore read after: a file written in
between is in the zip and unused, one deleted in between is one no record
refers to (Odoo deletes only those). What it says goes to the error output;
the zip is never complete when it fails (the caller checks it is a zip)."""

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from contextlib import closing

import odoo

try:
    from odoo.service.db import dump_db_manifest
except ImportError:
    # Odoo 20: the database manager's functions are in odoo.modules.db
    from odoo.modules.db import _dump_db_manifest as dump_db_manifest
from odoo.tools.misc import exec_pg_environ, find_pg_tool

DATABASE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}\Z")
CHUNK = 1 << 20


def say(text):
    sys.stderr.write(f"stream_dump: {text}\n")
    sys.stderr.flush()


def main(argv):
    if len(argv) not in (1, 2) or argv[1:] not in ([], ["--no-filestore"]) or not DATABASE.match(argv[0]):
        raise SystemExit("usage: <database> [--no-filestore]")
    name, with_filestore = argv[0], not argv[1:]
    # the zip's bytes alone on the output: anything printed goes to the error output
    output, sys.stdout = sys.stdout.buffer, sys.stderr
    odoo.tools.config.parse_config([])
    # dump_db_manifest is one of the database manager's functions: allowed in this process only (list_db is
    # False in the instance's odoo.conf, its web manager stays closed), as legacy_db.py does
    odoo.tools.config["list_db"] = True
    # closed only when everything is in it: on a failure the zip has no central directory, so it is no zip
    # (a with block would close it, and a dump.sql cut short would look like a backup); see os._exit below
    out = zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, allowZip64=True)
    dump = subprocess.Popen([find_pg_tool("pg_dump"), "--no-owner", name], env=exec_pg_environ(),
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    with out.open("dump.sql", "w", force_zip64=True) as entry:
        shutil.copyfileobj(dump.stdout, entry, CHUNK)
    if dump.wait():
        raise SystemExit(f"pg_dump of {name} ended with exit code {dump.returncode}")
    with closing(odoo.sql_db.db_connect(name).cursor()) as cr:
        manifest = dump_db_manifest(cr)
    out.writestr("manifest.json", json.dumps(manifest, indent=4))
    files = 0
    folder = odoo.tools.config.filestore(name)
    if with_filestore and os.path.isdir(folder):
        for top, dirs, names in os.walk(folder):
            dirs.sort()
            for file_name in sorted(names):
                path = os.path.join(top, file_name)
                out.write(path, "filestore/" + os.path.relpath(path, folder))
                files += 1
    out.close()
    say(f"database {name} dumped " + (f"with {files} files of its filestore" if with_filestore
                                       else "without its filestore"))


try:
    main(sys.argv[1:])
except BaseException as exc:  # noqa: BLE001 - said, then out without closing the zip
    say(str(exc) if isinstance(exc, SystemExit) else f"{type(exc).__name__}: {exc}")
    sys.stderr.flush()
    # no finalizer: ZipFile's __del__ closes the zip, its central directory written after a dump cut short
    os._exit(1)
