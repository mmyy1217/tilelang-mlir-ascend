"""Install the bundled release, enable this project, and print its verified live URL."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

from preview import preview, projectctl

ASSETS = Path(__file__).resolve().parents[1] / 'assets'


def write_file(path, data, mode):
    if (not path.is_symlink() and path.is_file() and path.read_bytes() == data
            and (os.name == 'nt' or (path.stat().st_mode & 0o777) == mode)):
        return
    fd, name = tempfile.mkstemp(dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def install(workspace):
    pin = projectctl.read(ASSETS / 'release.json')
    blob = (ASSETS / 'harness-tracer.pyz').read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    projectctl.require(digest == pin['sha256'] and re.fullmatch('[0-9a-f]{40}', pin['commit']),
                       'bundled harness-tracer differs from release.json; restore the managed skills')
    directory = workspace.directory / '.tracing-runtime' / digest
    projectctl.require(directory.resolve() == directory, 'tracing runtime must not traverse a symlink')
    directory.mkdir(parents=True, exist_ok=True)
    cli = directory / 'harness-tracer'
    launcher = f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I "${{0%/*}}/harness-tracer.pyz" "$@"\n'
    with projectctl.lock(directory / '.install.lock'):
        write_file(directory / 'harness-tracer.pyz', blob, 0o644)
        if os.name == 'nt':
            cli = directory / 'harness-tracer.pyz'
        else:
            write_file(cli, launcher.encode(), 0o755)
    return cli, pin


def enable(workspace, project, owner, pi=False):
    with workspace.edit(project, owner):
        cli, pin = install(workspace)
        if pi:
            extension = workspace.root / '.pi/extensions/operator-harness-tracing.ts'
            old_asset = ASSETS.parents[1] / 'harness-tracing-show/assets' / extension.name
            if extension.is_symlink() and (extension.parent / os.readlink(extension)).resolve() == old_asset.resolve():
                extension.unlink()
            if not extension.is_symlink() and not extension.exists():
                extension.parent.mkdir(parents=True, exist_ok=True)
                if os.name == 'nt':
                    entry = os.path.relpath(ASSETS / 'pi-tracing-check.mjs', extension.parent)
                    source = (ASSETS / extension.name).read_text(encoding='utf-8')
                    write_file(extension, source.replace('./pi-tracing-check.mjs', Path(entry).as_posix()).encode(), 0o644)
                else:
                    extension.symlink_to(os.path.relpath(ASSETS / extension.name, extension.parent))
        current = workspace.tracing_status(project)
        cfg = current['config'] or {}
        base = projectctl.validate_tracing_store_dir(workspace.root, project,
                    cfg.get('store_dir', projectctl.default_tracing_store_dir(project)))
        trace = cfg.get('trace_id', f'harness-{project}')
        check = subprocess.run(projectctl.tracing_argv(cli) + ['--dir', str(base), '--trace', trace, '--json', 'doctor'],
                               cwd=workspace.root, check=True, capture_output=True, text=True, timeout=60)
        try:
            doctor = json.loads(check.stdout)
        except ValueError as exc:
            raise ValueError('harness-tracer doctor returned invalid JSON') from exc
        projectctl.require(isinstance(doctor, dict) and doctor.get('version') == pin['version'],
                           'harness-tracer doctor must return the pinned version ' + pin['version'])
    workspace.set_tracing(project, owner, True, command=cli.relative_to(workspace.root).as_posix())
    result = preview(workspace, project, False)
    return dict(result, version=pin['version'], commit=pin['commit'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--project', required=True)
    parser.add_argument('--owner', required=True)
    parser.add_argument('--pi', action='store_true', help='install the project-local pi SSH guard')
    args = parser.parse_args()
    try:
        result = enable(projectctl.Workspace(args.workspace), args.project, args.owner, pi=args.pi)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'tracing enable: {exc}\n')
    print(json.dumps(result, ensure_ascii=False))
