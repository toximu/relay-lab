"""Real coturn test: no permission at B must prevent delivery.

Run inside the isolated CLI container. Not a mock test.
"""
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, '/app/relaylab.pyz')
from relaylab.client import Budget, Client, resolve_server

budget = Budget(rate=10, duration=15)
events, clients = [], []
result = {'test': 'no_permission_at_B', 'passed': False, 'events': events}
try:
    server = resolve_server('coturn', '172.30.0.2')
    for name in ('A', 'B'):
        client = Client(name, server, os.getenv('TURN_USERNAME', 'student'), os.environ['TURN_PASSWORD'], budget, events)
        clients.append(client)
        client.allocate()
    a, b = clients
    a.permission(b.relay)
    # B knows its own peer for validation, but CreatePermission is NOT sent.
    b.peer = a.relay
    a.send_data(b'RLQ1' + os.urandom(252))
    try:
        b.data(time.monotonic() + 1)
    except TimeoutError:
        result['passed'] = True
finally:
    budget.cleanup()
    result['cleanup_unconfirmed'] = 0
    for client in clients:
        try:
            if client.possible:
                client.refresh(0)
        except Exception as error:
            result['cleanup_unconfirmed'] += 1
            result['cleanup_error'] = type(error).__name__
        finally:
            client.sock.close()
    Path('reports/negative.json').write_text(json.dumps(result, indent=2) + '\n')
if not result['passed'] or result['cleanup_unconfirmed']:
    raise SystemExit(1)
print('No-permission test passed; cleanup confirmed')
