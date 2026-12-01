"""Return a verified project-specific local preview URL for a Harness reply."""
import argparse
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'harness-new-project/scripts'))
import projectctl


def live_url(directory, binding):
    try:
        cached = json.loads((directory / 'live-preview.json').read_text())
        if not isinstance(cached, dict) or any(cached.get(k) != v for k, v in binding.items()):
            return None
        port = cached.get('port')
        if type(port) is not int or not 0 < port < 65536:
            return None
        conn = HTTPConnection('127.0.0.1', port, timeout=1)
        try:
            conn.request('GET', '/api/preview')
            response = conn.getresponse()
            if response.status == 200 and json.loads(response.read(8192)) == binding:
                return f'http://127.0.0.1:{port}/'
        finally:
            conn.close()
    except (OSError, ValueError, HTTPException):
        pass
    return None


def preview(workspace, project, status_only):
    state = workspace.tracing_status(project)
    if not state['enabled']:
        return {'state': 'disabled', 'live_url': None}
    cfg = state['config']
    base = projectctl.validate_tracing_store_dir(workspace.root, project, cfg['store_dir'])
    project_dir = workspace.project(project)
    directory = base / 'traces' / cfg['trace_id']
    projectctl.validate_tracing_store_dir(workspace.root, project, directory.relative_to(workspace.root))
    binding = dict(trace_id=cfg['trace_id'], store_dir=str(base), project_dir=str(project_dir), project_id=project)
    offline = directory / 'index.html'
    if status_only:
        url = live_url(directory, binding)
        return {'state': 'serving' if url else 'stopped', 'live_url': url,
                'viewer_path': str(offline) if offline.is_file() else None}

    projectctl.require(state['cli_found'], 'configured harness-tracer executable is unavailable')
    cli = Path(state['cli_path'])
    runtime_root = workspace.directory / '.tracing-runtime'
    release = cli.parent.name if cli.parent.parent == runtime_root and cli.name in ('harness-tracer', 'agent-trace', 'harness-tracer.pyz') else None
    pin = Path(__file__).resolve().parents[1] / 'assets/release.json'
    follow = release is not None and release == projectctl.read(pin)['sha256']
    cmd = projectctl.tracing_argv(cli) + ['--dir', str(base), '--trace', cfg['trace_id']]
    directory.mkdir(parents=True, exist_ok=True)
    with projectctl.lock(directory / '.preview.lock'):
        if not follow and (project_dir / 'search/tree.json').is_file():
            workspace.export_timeline_check(project, projectctl.read(project_dir / 'search/tree.json'))
            subprocess.run(cmd + ['sync-harness', '--project-dir', str(project_dir)], cwd=workspace.root,
                           stdout=subprocess.DEVNULL, timeout=60, check=True)
        url = live_url(directory, binding)
        marker = directory / 'preview-release.json'
        old_url = None
        if release and url:
            try:
                prior = projectctl.read(marker)
            except (OSError, ValueError):
                prior = None
            if prior != {'sha256': release, 'url': url}:
                old_url, url = url, None
        if not url:
            with tempfile.TemporaryFile() as errors:
                detach = ({'creationflags': subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
                          if os.name == 'nt' else {'start_new_session': True})
                process = subprocess.Popen(cmd + ['serve', '--host', '127.0.0.1', '--port', '0'] + (['--follow-harness'] if follow else []),
                                           cwd=workspace.root, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=errors, **detach)
                deadline = time.monotonic() + 8
                try:
                    while time.monotonic() < deadline and process.poll() is None:
                        url = live_url(directory, binding)
                        if url and url != old_url:
                            break
                        url = None
                        time.sleep(0.1)
                finally:
                    if not url and process.poll() is None:
                        process.terminate()
                        process.wait(timeout=4)
                if not url:
                    errors.seek(0)
                    raise ValueError(errors.read(2000).decode(errors='replace').strip() or
                                     'could not verify the preview URL; check the configured harness-tracer version')
        if follow:
            port = int(url.split(':')[-1].strip('/'))
            conn = HTTPConnection('127.0.0.1', port, timeout=65)
            try:
                conn.request('GET', '/api/selfcheck')
                response = conn.getresponse()
                projectctl.require(response.status == 200, 'preview self-check unavailable')
                health = json.loads(response.read())
                projectctl.require(health.get('state') in ('current', 'awaiting_first_sync', 'updating'),
                                   'preview self-check: ' + json.dumps(health, ensure_ascii=False))
            finally:
                conn.close()
        if release:
            projectctl.atomic(marker, {'sha256': release, 'url': url})
    return {'state': 'serving' if offline.is_file() else 'awaiting_first_sync', 'live_url': url,
            'viewer_path': str(offline) if offline.is_file() else None}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--project', required=True)
    parser.add_argument('--status', action='store_true', help='only check an existing viewer')
    args = parser.parse_args()
    try:
        result = preview(projectctl.Workspace(args.workspace), args.project, args.status)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'preview: {exc}\n')
    print(json.dumps(result, ensure_ascii=False))
