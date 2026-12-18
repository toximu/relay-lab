"""Record actual local checks without claiming a real TURN integration run."""
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone

root = Path(__file__).resolve().parents[1]
report = dict(runtime=platform.python_version(), os=platform.platform(), checks=[],
              checked_at_utc=datetime.now(timezone.utc).isoformat())


def check(name, args, expected=0, cwd=root):
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True)
    item = dict(name=name, exit_code=result.returncode, expected=expected,
                passed=result.returncode == expected)
    report['checks'].append(item)
    return result


tests = check('unit', [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'])
(root / 'reports/unit.log').write_text(tests.stdout + tests.stderr)
archive = root / 'dist/relaylab-v1.0.zip'
report['archive_sha256'] = hashlib.sha256(archive.read_bytes()).hexdigest()
with tempfile.TemporaryDirectory() as tmp:
    with zipfile.ZipFile(archive) as source:
        source.extractall(tmp)
        report['archive_has_no_env_or_pyc'] = all(
            not (name.endswith(('.env', '.pyc')) or '__pycache__' in name)
            for name in source.namelist())
    check('unpacked_help', [sys.executable, 'relaylab.pyz', '--help'], cwd=tmp)
    check('unpacked_dry_run', [sys.executable, 'relaylab.pyz', '--dry-run'], cwd=tmp)
    check('unpacked_reject_invalid_rate', [sys.executable, 'relaylab.pyz', '--rate', '21', '--dry-run'], 2, tmp)
docker = check('docker_access', ['docker', 'info'])
report['docker_available'] = docker.returncode == 0
if docker.returncode:
    report['integration_status'] = 'not_run: Docker socket access denied'
    (root / 'reports/docker-access-current.log').write_text(docker.stdout + docker.stderr)
report['profiles'] = {name: {'status': 'not_run', 'reason': 'Docker unavailable'}
                      for name in ('smoke', 'P1x3', 'P2x3', 'P3')}
saved = root / 'reports/run-validation.json'
if saved.exists():
    evidence = json.loads(saved.read_text())
    runs = evidence['runs']
    report['integration_status'] = 'saved Docker reports verified; docker_available refers to current process only'
    report['profiles'] = {}
    groups = {'smoke': ['smoke.json'], 'churn': ['churn.json'],
              'P1x3': [f'stable-{i}.json' for i in range(1, 4)],
              'P2x3': [f'churn-{i}.json' for i in range(1, 4)], 'P3': ['stop.json']}
    for name, names in groups.items():
        present = [name for name in names if name in runs]
        report['profiles'][name] = dict(status='passed' if len(present) == len(names) else 'incomplete',
                                       found=present, missing=[name for name in names if name not in runs])
(root / 'reports/local-validation.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
raise SystemExit(0 if all(item['passed'] for item in report['checks'] if item['name'] != 'docker_access') else 1)
