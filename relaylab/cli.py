import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import secrets
import signal
import struct
import time

from . import __version__
from .client import Budget, Client, Stopped, TurnError, resolve_server, validate_ip


def payload_id(payload):
    if len(payload) < 20 or payload[:4] != b'RLQ1':
        raise ValueError('invalid request marker')
    return payload[:20]


def classify(payload, expected, seen):
    try:
        identifier = payload_id(payload)
    except ValueError:
        return 'foreign'
    if identifier in seen:
        return 'duplicate'
    if identifier != payload_id(expected):
        return 'foreign'
    return 'verified' if payload == expected else 'mismatch'


def percentile(values, percent):
    return sorted(values)[max(0, math.ceil(len(values) * percent / 100) - 1)] if values else None


def echo(a, b, payload, report, seen_a, seen_b):
    started = a.send_data(payload)
    report['echo_sent'] += 1
    report['payload_bytes_sent'] += len(payload)
    deadline = min(a.budget.deadline, started + 1.5)
    outcome = None
    try:
        while True:
            data = b.data(deadline)
            kind = classify(data, payload, seen_b)
            if kind in ('foreign', 'duplicate'):
                report['echo_' + kind] += 1
                continue
            seen_b.add(payload_id(data))
            b.send_data(data)  # B alone echoes requests, A never echoes a response.
            break
        while True:
            data = a.data(deadline)
            kind = classify(data, payload, seen_a)
            if kind in ('foreign', 'duplicate'):
                report['echo_' + kind] += 1
                continue
            seen_a.add(payload_id(data))
            outcome = kind
            break
    except TimeoutError:
        outcome = 'timeout'
    except Stopped:
        outcome = 'cancelled'
        raise
    finally:
        if outcome:
            report['echo_' + outcome] += 1
            record = dict(id=payload[:20].hex(), sha256=hashlib.sha256(payload).hexdigest(),
                          bytes=len(payload), outcome=outcome)
            if outcome == 'verified':
                latency = (time.monotonic() - started) * 1000
                report['latency_ms'].append(latency)
                report['payload_bytes_verified'] += len(payload)
                record['latency_ms'] = latency
            report['echo_records'].append(record)


def parser():
    p = argparse.ArgumentParser(description='RelayLab: два TURN-клиента, relay echo и cleanup.')
    p.add_argument('--version', action='version', version=__version__)
    p.add_argument('--server', default='coturn')
    p.add_argument('--allowed-ip', default='172.30.0.2')
    p.add_argument('--profile', choices=('churn', 'stable', 'smoke', 'stop', 'warmup'), default='churn')
    p.add_argument('--rate', type=float, default=5, help='общий UDP rate, 1..20, без всплесков')
    p.add_argument('--duration', type=float, default=60, help='новые операции, 1..60 секунд')
    p.add_argument('--budget', type=int, default=1000, help='все UDP-отправки, 120..1000')
    p.add_argument('--payload-size', type=int, default=256, help='64..512 байт, включая ID')
    p.add_argument('--report', default='reports/run.json')
    p.add_argument('--dry-run', action='store_true', help='проверить параметры без DNS и UDP')
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if not (1 <= args.rate <= 20 and 1 <= args.duration <= 60 and
            120 <= args.budget <= 1000 and 64 <= args.payload_size <= 512):
        p.error('rate=1..20, duration=1..60, budget=120..1000, payload-size=64..512')
    if args.dry_run:
        # IP validation is still required; DNS is intentionally not performed.
        try:
            validate_ip(args.allowed_ip)
        except ValueError as error:
            p.error(str(error))
        print(json.dumps(dict(profile=args.profile, rate=args.rate, payload_size=args.payload_size,
                              network_used=False, version=__version__)))
        return 0
    username, password = os.getenv('TURN_USERNAME', 'student'), os.getenv('TURN_PASSWORD', '')
    if not password or not (username + password).isascii() or ':' in username:
        p.error('задайте ASCII TURN_PASSWORD через окружение; username не должен содержать двоеточие')
    report = dict(version=__version__, runtime=platform.python_version(), os=platform.platform(),
                  profile=args.profile, rate_limit=args.rate, payload_size=args.payload_size,
                  cycles_started=0, cycles_success=0, cycles_failed=0, cycles_cancelled=0,
                  allocated_total=0, deleted_confirmed=0, cleanup_unconfirmed=0,
                  allocation_unknown=0, active_peak=0, events=[], echo_records=[], latency_ms=[],
                  payload_bytes_sent=0, payload_bytes_verified=0, stop_reason=None)
    for metric in ('sent', 'verified', 'timeout', 'mismatch', 'duplicate', 'foreign', 'cancelled'):
        report['echo_' + metric] = 0
    budget = Budget(args.rate, args.duration, args.budget)
    operations_deadline = budget.deadline
    previous_handler = signal.signal(signal.SIGINT, lambda *_: setattr(budget, 'stop', True))
    run_id = secrets.token_bytes(8)
    cycles, count = {'churn': (10, 5), 'stable': (1, 50), 'smoke': (2, 3),
                     'stop': (10, 5), 'warmup': (1, 1)}[args.profile]
    try:
        server = resolve_server(args.server, args.allowed_ip)
        report['server'] = list(server)
        for cycle in range(cycles):
            budget.check()
            report['cycles_started'] += 1
            clients = []
            before = report['echo_verified']
            outcome = 'failed'
            try:
                for name in ('A', 'B'):
                    client = Client(name, server, username, password, budget, report['events'])
                    clients.append(client)
                    client.allocate()
                    report['allocated_total'] += 1
                    report['active_peak'] = max(report['active_peak'], len(clients))
                a, b = clients
                if a.local == b.local or a.relay == b.relay:
                    raise ValueError('clients/relays must be independent')
                a.permission(b.relay)
                b.permission(a.relay)
                seen_a, seen_b = set(), set()
                for seq in range(count):
                    budget.check()
                    if seq == count // 2:
                        a.refresh()
                        b.refresh()
                    payload = (b'RLQ1' + run_id + struct.pack('!II', cycle, seq) +
                               secrets.token_bytes(args.payload_size - 20))
                    echo(a, b, payload, report, seen_a, seen_b)
                    if args.profile == 'stop' and report['echo_sent'] == 2:
                        budget.stop = True
                        budget.check()
                outcome = 'success' if report['echo_verified'] - before == count else 'failed'
            except Stopped:
                outcome = 'cancelled'
                raise
            finally:
                budget.cleanup()
                for client in clients:
                    try:
                        if client.possible:
                            client.refresh(0)
                            report['deleted_confirmed'] += 1
                    except (Stopped, TimeoutError, TurnError, ValueError, OSError, KeyError) as error:
                        report['cleanup_unconfirmed'] += 1
                        client.event('cleanup_unconfirmed', lifetime=client.lifetime,
                                     error=type(error).__name__)
                    finally:
                        if client.relay is None and client.possible:
                            report['allocation_unknown'] += 1
                        client.sock.close()
                        client.event('socket_closed', invalid=client.invalid, late=client.late)
                if outcome == 'success' and report['cleanup_unconfirmed']:
                    outcome = 'failed'
                report['cycles_' + outcome] += 1
                budget.cleaning = False
                budget.deadline = operations_deadline
            if report['cleanup_unconfirmed']:
                raise Stopped('cleanup unconfirmed; no new allocations allowed')
    except (Stopped, TimeoutError, TurnError, ValueError, OSError, KeyError) as error:
        # Fixed messages only, never serialize credentials or binary responses.
        report['stop_reason'] = str(error) if isinstance(error, (Stopped, TurnError)) else type(error).__name__
    finally:
        signal.signal(signal.SIGINT, previous_handler)
        observation = time.monotonic() - budget.start
        window = (budget.last_send - budget.first_send) if budget.count > 1 else 0
        report.update(observation_s=observation, send_window_s=window,
                      sent_datagrams=budget.count, actual_rate=budget.count / window if window else 0,
                      udp_destinations=[list(x) for x in sorted(budget.destinations)],
                      verified_goodput_Bps=report['payload_bytes_verified'] / observation,
                      echo_success_rate=report['echo_verified'] / report['echo_sent'] if report['echo_sent'] else 0,
                      latency_n=len(report['latency_ms']), p50_ms=percentile(report['latency_ms'], 50),
                      p95_ms=percentile(report['latency_ms'], 95),
                      active_client_remainder=report['cleanup_unconfirmed'],
                      server_remainder_verified=False)
        report['ok'] = (report['cycles_success'] == cycles and not report['cleanup_unconfirmed']
                        and report['echo_verified'] == cycles * count and report['stop_reason'] is None)
        destination = Path(args.report)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f"cycles={report['cycles_success']}/{report['cycles_started']} "
              f"echo={report['echo_verified']}/{report['echo_sent']} "
              f"cleanup_unconfirmed={report['cleanup_unconfirmed']} report={destination}")
    return 0 if report['ok'] else 1
