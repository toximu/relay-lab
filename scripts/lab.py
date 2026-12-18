"""One-command Docker lab; all profiles run sequentially."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path


def command(*args, expected=0):
    result = subprocess.run(args, check=False)
    if result.returncode != expected:
        raise SystemExit(f'Command failed (exit {result.returncode}): {" ".join(args)}')


def cleanup_cli(project):
    # Scope cleanup to this Compose project's disposable CLI service.
    result = subprocess.run(
        ['docker', 'ps', '--all', '--filter', f'label=com.docker.compose.project={project}',
         '--filter', 'label=com.docker.compose.service=cli',
         '--format', '{{.ID}} {{.State}}'],
        check=True, capture_output=True, text=True)
    containers = [line.split() for line in result.stdout.splitlines() if line.strip()]
    if any(state not in ('created', 'exited', 'dead') for _, state in containers):
        raise SystemExit('A CLI container is still active. Wait for it to finish; do not run profiles in parallel.')
    if containers:
        # No --force: a container that starts concurrently will not be killed.
        command('docker', 'rm', *(identifier for identifier, _ in containers))


def profile(name, output, expected=0):
    command('docker', 'compose', 'run', '--rm', '-T', 'cli', '--profile', name,
            '--report', 'reports/' + output, expected=expected)
    data = json.loads(Path('reports', output).read_text())
    if data['cleanup_unconfirmed'] or len(data['udp_destinations']) != 1:
        raise SystemExit('Cleanup/destination check failed')
    if expected == 0 and not data['ok']:
        raise SystemExit('Echo acceptance failed')
    if name == 'stop' and not (data['cycles_cancelled'] == 1 and data['echo_sent'] == 2):
        raise SystemExit('Controlled stop check failed')


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('mode', choices=('smoke', 'churn', 'experiments'), default='churn', nargs='?')
    args = p.parse_args(argv)
    Path('reports').mkdir(exist_ok=True)
    command(sys.executable, 'scripts/init_env.py')
    config = subprocess.run(['docker', 'compose', 'config', '--format', 'json'],
                            capture_output=True, text=True, check=True)
    project = json.loads(config.stdout)['name']
    cleanup_cli(project)
    if Path('scripts/build.py').exists():
        command(sys.executable, 'scripts/build.py')
    command('docker', 'compose', 'build', 'cli')
    try:
        command('docker', 'compose', 'up', '-d', 'coturn')
        time.sleep(2)
        # Version and image digest are evidence, not guessed constants.
        with Path('reports/images.json').open('w') as output:
            subprocess.run(['docker', 'image', 'inspect', 'coturn/coturn:4.6.3'], stdout=output, check=True)
        if args.mode == 'smoke':
            profile('smoke', 'smoke.json')
            command('docker', 'compose', 'run', '--rm', '-T', '--entrypoint', 'python3', 'cli', '/app/negative.py')
        elif args.mode == 'churn':
            profile('churn', 'churn.json')
        else:
            for name in ('stable', 'churn'):
                for repeat in range(1, 4):
                    profile('warmup', f'warmup-{name}-{repeat}.json')
                    profile(name, f'{name}-{repeat}.json')
            profile('warmup', 'warmup-stop.json')
            profile('stop', 'stop.json', expected=1)
    finally:
        with Path('reports/coturn.log').open('w') as output:
            subprocess.run(['docker', 'compose', 'logs', '--no-color', 'coturn'], stdout=output, stderr=subprocess.STDOUT)
        try:
            cleanup_cli(project)
        finally:
            subprocess.run(['docker', 'compose', 'down', '--remove-orphans'], check=False)


if __name__ == '__main__':
    main()
