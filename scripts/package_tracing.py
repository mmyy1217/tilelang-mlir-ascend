"""Build the bundled offline harness-tracer from an exact Git revision (maintainers only)."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile
import io
import zipfile

DEST = Path(__file__).resolve().parents[1] / 'assets/skills/harness-tracer-show/assets'


def build(repo, commit):
    if not re.fullmatch('[a-f0-9]{40}', commit):
        raise ValueError('specify the full source commit')
    source = subprocess.check_output(['git', '-C', str(repo), 'archive', commit, 'harness_tracer', 'pyproject.toml'])
    files = {'__main__.py': b'from harness_tracer.cli import main\nraise SystemExit(main())\n'}
    with tarfile.open(fileobj=io.BytesIO(source)) as archive:
        for item in archive:
            if item.name == 'pyproject.toml':
                version = re.search(rb'^version = "([^"]+)"', archive.extractfile(item).read(), re.M)[1].decode()
            elif item.isfile() and item.name.startswith('harness_tracer/'):
                files[item.name] = archive.extractfile(item).read()
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, 'w') as out:
        dirs = {parent.as_posix() + '/' for key in files for parent in Path(key).parents if parent != Path('.')}
        for key in sorted(dirs):
            out.writestr(zipfile.ZipInfo(key), b'')
        for key, data in sorted(files.items()):
            out.writestr(zipfile.ZipInfo(key), data, compress_type=zipfile.ZIP_DEFLATED)
    blob = payload.getvalue()
    lock = dict(version=version, commit=commit, sha256=hashlib.sha256(blob).hexdigest())
    return blob, lock


def package(repo, commit):
    blob, lock = build(repo, commit)
    DEST.mkdir(parents=True, exist_ok=True)
    (DEST / 'harness-tracer.pyz').write_bytes(blob)
    (DEST / 'release.json').write_text(json.dumps(lock, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path)
    parser.add_argument('commit', nargs='?')
    parser.add_argument('--check', action='store_true', help='rebuild the locked commit and compare without writing')
    args = parser.parse_args()
    if args.check:
        if args.commit:
            parser.error('--check reads the source commit from release.json')
        lock = json.loads((DEST / 'release.json').read_bytes())
        blob, expected = build(args.repo, lock['commit'])
        if expected != lock or blob != (DEST / 'harness-tracer.pyz').read_bytes():
            parser.exit(1, 'bundle or release metadata differs from the locked source build\n')
        print('Verified harness-tracer.pyz against ' + lock['commit'])
    elif args.commit:
        package(args.repo, args.commit)
    else:
        parser.error('provide a full source commit or --check')
