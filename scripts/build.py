"""Dependency-free builder: runnable zipapp plus a distribution ZIP."""
from pathlib import Path
import hashlib
import shutil
import tempfile
import zipapp
import zipfile

root = Path(__file__).resolve().parents[1]
dist = root / 'dist'
dist.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    staging = Path(tmp)
    shutil.copytree(root / 'relaylab', staging / 'relaylab', ignore=shutil.ignore_patterns('__pycache__'))
    (staging / '__main__.py').write_text('from relaylab.cli import main\nraise SystemExit(main())\n')
    zipapp.create_archive(staging, dist / 'relaylab.pyz', interpreter='/usr/bin/env python3')
archive = dist / 'relaylab-v1.0.zip'
with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as output:
    output.write(dist / 'relaylab.pyz', 'relaylab.pyz')
    for name in ('README.md', 'LICENSE', 'THIRD_PARTY.md', 'docker-compose.yml', 'Dockerfile', '.dockerignore'):
        output.write(root / name, name)
    for directory in ('docker', 'scripts'):
        for source in sorted((root / directory).glob('*')):
            if source.is_file() and (directory == 'docker' or source.name in ('init_env.py', 'lab.py', 'negative.py')):
                output.write(source, source.relative_to(root))
    # Dockerfile accepts the same package both from checkout and distribution.
    output.write(dist / 'relaylab.pyz', 'dist/relaylab.pyz')
checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
(dist / 'SHA256SUMS').write_text(f'{checksum}  {archive.name}\n', encoding='ascii')
print(f'{archive.name} sha256={checksum}')
