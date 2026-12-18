"""Validate saved TURN runs and export measured metrics; missing runs stay missing."""
import csv
import hashlib
import json
import math
from pathlib import Path

root = Path(__file__).resolve().parents[1]
directory = root / 'reports'
fields = ['file', 'profile', 'cycles_started', 'cycles_success', 'cycles_cancelled',
          'allocated_total', 'deleted_confirmed', 'cleanup_unconfirmed', 'echo_sent',
          'echo_verified', 'echo_timeout', 'echo_mismatch', 'payload_bytes_verified',
          'p50_ms', 'p95_ms', 'latency_n', 'verified_goodput_Bps', 'sent_datagrams',
          'actual_rate', 'observation_s']
summary = {'runs': {}, 'checks': {}, 'incomplete': {}, 'experiment_complete': False}
rows = []
for path in sorted(directory.glob('*.json')):
    if path.stem not in ('smoke', 'churn', 'stop', 'negative', 'downloaded-churn') and not path.stem.startswith(('stable-', 'churn-', 'warmup-')):
        continue
    try:
        data = json.loads(path.read_text())
    except (ValueError, OSError) as error:
        summary['incomplete'][path.name] = type(error).__name__
        continue
    if path.stem == 'negative':
        assert data['passed'] and data['cleanup_unconfirmed'] == 0
        summary['checks']['no_permission_at_B'] = True
        continue
    assert data['echo_sent'] == sum(data['echo_' + key] for key in ('verified', 'timeout', 'mismatch', 'cancelled'))
    records = data['echo_records']
    assert len(records) == data['echo_sent']
    assert len({record['id'] for record in records}) == len(records)
    assert all(len(record['sha256']) == 64 for record in records)
    verified = [record for record in records if record['outcome'] == 'verified']
    assert len(verified) == data['echo_verified'] == data['latency_n']
    assert sum(record['bytes'] for record in verified) == data['payload_bytes_verified']
    timings = sorted(data['latency_ms'])
    for pct in (50, 95):
        expected = timings[math.ceil(len(timings) * pct / 100) - 1] if timings else None
        assert expected == data[f'p{pct}_ms']
    assert data['udp_destinations'] == [['172.30.0.2', 3478]]
    assert data['active_peak'] <= 2 and data['sent_datagrams'] <= 1000 and data['observation_s'] <= 110
    assert data['cleanup_unconfirmed'] == 0
    if path.stem != 'stop':
        assert data['ok'] and data['allocated_total'] == data['deleted_confirmed']
    else:
        assert data['cycles_cancelled'] == 1 and data['echo_sent'] == 2
    events = data['events']
    assert sum(e['action'] == 'allocated' for e in events) == data['allocated_total']
    assert sum(e['action'] == 'deleted' for e in events) == data['deleted_confirmed']
    row = {field: data.get(field) for field in fields}
    row['file'] = path.name
    rows.append(row)
    summary['runs'][path.name] = dict(row, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        allocation_lifetimes=sorted({e['lifetime'] for e in events if e['action'] == 'allocated'}),
        refresh_lifetimes=sorted({e['lifetime'] for e in events if e['action'] == 'refreshed'}),
        validated=True)
expected = [f'{profile}-{repeat}.json' for profile in ('stable', 'churn') for repeat in range(1, 4)] + ['stop.json']
summary['missing_experiments'] = [name for name in expected if name not in summary['runs']]
summary['experiment_complete'] = not summary['missing_experiments']
summary['checks']['raw_run_consistency'] = True
summary['server_log_last_allocation_count'] = None
log = directory / 'coturn.log'
if log.exists():
    for line in log.read_text().splitlines():
        if 'Global turn allocation count' in line and ', now ' in line:
            summary['server_log_last_allocation_count'] = int(line.rsplit(', now ', 1)[1])
summary['package_sha256'] = hashlib.sha256((root / 'dist/relaylab-v1.0.zip').read_bytes()).hexdigest()
with (directory / 'metrics.csv').open('w', newline='') as output:
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
(directory / 'run-validation.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n')
print(f'Validated {len(rows)} runs; full experiments: {summary["experiment_complete"]}')
print('Missing experiments:', ', '.join(summary['missing_experiments']) or 'none')
