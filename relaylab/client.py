import ipaddress
import socket
import time

from . import stun as s


class Stopped(Exception):
    pass


class TurnError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(f'TURN error {code}')


def validate_ip(allowed):
    ip = ipaddress.IPv4Address(allowed)
    private = any(ip in ipaddress.ip_network(net) for net in
                  ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
    if not private or str(ip).endswith('.0') or str(ip).endswith('.255'):
        raise ValueError('allowed IP must be a unicast RFC1918 Docker address')
    return str(ip)


def resolve_server(name, allowed):
    ip = validate_ip(allowed)
    addresses = {entry[4][0] for entry in socket.getaddrinfo(name, 3478, socket.AF_INET, socket.SOCK_DGRAM)}
    if addresses != {ip}:
        raise ValueError('DNS must resolve only to the allowed Docker IP')
    return ip, 3478


class Budget:
    """One limiter for both sockets, retries, echo and cleanup; no catch-up."""
    def __init__(self, rate=5, duration=60, limit=1000):
        self.rate, self.limit = rate, limit
        self.start = time.monotonic()
        self.deadline = self.start + duration
        self.total_deadline = self.start + 110
        self.next_send = self.start
        self.first_send = self.last_send = None
        self.count = 0
        self.stop = False
        self.cleaning = False
        self.destinations = set()

    def check(self):
        if (self.stop and not self.cleaning) or time.monotonic() >= self.deadline:
            raise Stopped('cancelled or deadline reached')

    def cleanup(self):
        self.cleaning = True
        self.deadline = min(time.monotonic() + 10, self.total_deadline)

    def send(self, sock, packet):
        self.check()
        if len(packet) > 1200:
            raise ValueError('datagram exceeds 1200 bytes')
        maximum = self.limit if self.cleaning else self.limit - 100
        if self.count >= maximum:
            raise Stopped('datagram budget exhausted')
        while time.monotonic() < self.next_send:
            self.check()
            time.sleep(min(.02, self.next_send - time.monotonic()))
        self.check()
        sock.send(packet)  # UDP connected exclusively to the checked coturn address.
        now = time.monotonic()
        self.first_send = now if self.first_send is None else self.first_send
        self.last_send = now
        self.next_send = now + 1 / self.rate
        self.count += 1
        self.destinations.add(sock.getpeername())
        return now


class Client:
    def __init__(self, name, server, username, password, budget, events):
        self.name, self.server, self.username = name, server, username
        self.password, self.budget, self.events = password, budget, events
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect(server)
        self.local = self.sock.getsockname()
        self.realm = self.nonce = self.key = None
        self.relay = self.peer = None
        self.lifetime = 0
        self.possible = False
        self.invalid = self.late = 0

    def event(self, action, **values):
        self.events.append(dict(client=self.name, action=action, **values))

    def receive(self, deadline):
        while time.monotonic() < deadline:
            self.budget.check()
            self.sock.settimeout(min(.05, max(.001, deadline - time.monotonic())))
            try:
                raw = self.sock.recv(1201)
                if len(raw) > 1200:
                    self.invalid += 1
                    continue
                return raw
            except socket.timeout:
                continue
        raise TimeoutError('educational UDP timeout')

    def request(self, method, attrs=(), authenticated=True):
        # New ID on auth retry; retransmissions reuse the exact same bytes/ID.
        stale_retry = initial_retry = 0
        while True:
            signed = authenticated and self.key is not None
            auth = [(s.USERNAME, self.username.encode()), (s.REALM, self.realm),
                    (s.NONCE, self.nonce)] if signed else []
            packet = s.encode(method, attrs=list(attrs) + auth, key=self.key if signed else None)
            tid = packet[8:20]
            response = None
            for attempt in range(3):
                if method == s.ALLOCATE and signed:
                    self.possible = True  # A lost success must still trigger cleanup.
                self.budget.send(self.sock, packet)
                deadline = min(self.budget.deadline, time.monotonic() + .5 * 2 ** attempt)
                while time.monotonic() < deadline:
                    try:
                        raw = self.receive(deadline)
                    except TimeoutError:
                        break
                    if raw[8:20] != tid:
                        self.late += 1
                        continue
                    try:
                        parsed = s.parse(raw, self.key if signed else None, signed)
                        m, cls, _, values = parsed
                        if m != method or cls not in (s.SUCCESS, s.ERROR):
                            raise ValueError('wrong method/class')
                    except ValueError:
                        self.invalid += 1
                        continue
                    response = (cls, values)
                    break
                if response:
                    break
            if response is None:
                raise TimeoutError('STUN transaction timed out')
            cls, values = response
            if cls == s.SUCCESS:
                if authenticated and not signed:
                    raise ValueError('unsigned TURN success')
                self.event('response', method=method, status='success', transaction_id=tid.hex())
                return values
            code = s.error_code(values)
            self.event('response', method=method, status=code, transaction_id=tid.hex())
            if code == 401 and not signed and initial_retry == 0:
                initial_retry += 1
            elif code == 438 and signed and stale_retry == 0:
                stale_retry += 1
            else:
                raise TurnError(code)  # Includes 300: never follow redirects.
            self.realm, self.nonce = values[s.REALM], values[s.NONCE]
            if not self.realm or not self.nonce or len(self.realm) > 128 or len(self.nonce) > 512:
                raise ValueError('invalid auth challenge')
            self.key = s.credential_key(self.username, self.realm, self.password)

    def allocate(self):
        mapped = self.request(s.BINDING, authenticated=False)
        s.read_address(mapped[s.MAPPED])
        values = self.request(s.ALLOCATE, [(s.TRANSPORT, b'\x11\0\0\0'), (s.LIFETIME, s.uint(60))])
        self.relay = s.read_address(values[s.RELAY])
        if self.relay[0] != self.server[0] or not 49160 <= self.relay[1] <= 49179:
            raise ValueError('relay outside allowed coturn range')
        self.lifetime = s.number(values[s.LIFETIME])
        if self.lifetime <= 0:
            raise ValueError('zero allocation lifetime')
        self.event('allocated', local=list(self.local), relay=list(self.relay), lifetime=self.lifetime)

    def permission(self, peer):
        if peer[0] != self.server[0] or not 49160 <= peer[1] <= 49179:
            raise ValueError('peer outside own relay range')
        self.request(s.PERMISSION, [(s.PEER, s.xor_address(peer))])
        self.peer = peer
        self.event('permission', peer=list(peer))

    def send_data(self, payload):
        if self.peer is None or not 64 <= len(payload) <= 512:
            raise ValueError('missing own peer or invalid payload size')
        return self.budget.send(self.sock, s.encode(s.SEND, s.INDICATION,
                                [(s.PEER, s.xor_address(self.peer)), (s.DATA_ATTR, payload)]))

    def data(self, deadline):
        while True:
            raw = self.receive(deadline)
            try:
                method, cls, _, attrs = s.parse(raw)
                if method != s.DATA or cls != s.INDICATION:
                    self.late += 1
                    continue
                if s.read_address(attrs[s.PEER]) != self.peer:
                    raise ValueError('wrong peer')
                return attrs[s.DATA_ATTR]
            except (ValueError, KeyError):
                self.invalid += 1

    def refresh(self, lifetime=60):
        try:
            values = self.request(s.REFRESH, [(s.LIFETIME, s.uint(lifetime))])
        except TurnError as error:
            if lifetime == 0 and error.code == 437:
                self.possible = False
                self.event('deleted', reason='437')
                return
            raise
        actual = s.number(values[s.LIFETIME])
        if (lifetime == 0 and actual != 0) or (lifetime != 0 and actual == 0):
            raise ValueError('unexpected server lifetime')
        self.lifetime = actual
        if lifetime == 0:
            self.possible = False
        self.event('deleted' if lifetime == 0 else 'refreshed', lifetime=actual)
