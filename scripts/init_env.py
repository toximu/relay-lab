"""Generate local credentials; never overwrite existing credentials."""
from pathlib import Path
import secrets

path = Path('.env')
if path.exists():
    print('.env already exists')
else:
    with path.open('x', encoding='utf-8') as output:
        output.write('TURN_USERNAME=student\nTURN_PASSWORD=' + secrets.token_hex(24) + '\n')
    path.chmod(0o600)
    print('Created .env (not included in Git or packages)')
