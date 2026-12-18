import hashlib
import hmac
import struct
import unittest
from unittest.mock import Mock, patch

from relaylab import stun as s
from relaylab.cli import classify, main, payload_id, percentile
from relaylab.client import Budget, Client, Stopped, TurnError, resolve_server


class StunTests(unittest.TestCase):
    def test_header_methods_classes_tlv_padding(self):
        for method in (1, 3, 4, 6, 7, 8, 0xABC):
            for cls in range(4):
                raw = s.encode(method, cls, [(s.NONCE, b'abc'), (0x9000, b'x')])
                m, c, tid, attrs = s.parse(raw)
                self.assertEqual((m, c, len(tid)), (method, cls, 12))
                self.assertEqual(attrs[s.NONCE], b'abc')
                self.assertEqual(len(raw) % 4, 0)

    def test_invalid_headers_and_tlv(self):
        raw = s.encode(1, attrs=[(s.NONCE, b'abc')])
        damaged = [b'', raw[:19], raw[:-1], b'\xC0' + raw[1:],
                   raw[:4] + b'xxxx' + raw[8:], raw[:2] + b'\0\1' + raw[4:],
                   raw[:22] + b'\xff\xff' + raw[24:]]
        for value in damaged:
            with self.subTest(value=value), self.assertRaises(ValueError):
                s.parse(value)

    def test_xor_known_value(self):
        value = bytes.fromhex('0001a147e112a643')
        self.assertEqual(s.read_address(value), ('192.0.2.1', 32853))
        self.assertEqual(s.xor_address(('192.0.2.1', 32853)), value)
        with self.assertRaises(ValueError):
            s.read_address(b'\0\2' + bytes(18))

    def test_rfc5769_response_integrity_and_fingerprint(self):
        # RFC 5769 section 2.2, independent published test vector.
        raw = bytes.fromhex('0101003c2112a442b7e7a701bc34d686fa87dfae'
                            '8022000b7465737420766563746f7220'
                            '002000080001a147e112a643'
                            '000800142b91f599fd9e90c38c7489f92af9ba53f06be7d7'
                            '80280004c07d4c96')
        self.assertEqual(s.parse(raw, b'VOkJxbRl1RmTxUk/WvJxBt', True)[1], s.SUCCESS)
        with self.assertRaises(ValueError):
            s.parse(raw, b'wrong', True)
        with self.assertRaises(ValueError):
            s.parse(raw[:-1] + b'\0', b'VOkJxbRl1RmTxUk/WvJxBt', True)

    def test_integrity_encoder_independent_hmac(self):
        raw = s.encode(3, attrs=[(s.LIFETIME, s.uint(60))], key=b'key', tid=bytes(12))
        self.assertEqual(raw[-20:], hmac.digest(b'key', raw[:-24], 'sha1'))
        self.assertEqual(s.parse(raw, b'key', True)[3][s.LIFETIME], s.uint(60))
        with self.assertRaises(ValueError):
            s.parse(s.encode(3), b'key', True)

    def test_required_optional_and_duplicates(self):
        s.parse(s.encode(1, attrs=[(0x9001, b'')]))
        for attrs in ([(0x111, b'')], [(s.NONCE, b'a'), (s.NONCE, b'b')]):
            with self.assertRaises(ValueError):
                s.parse(s.encode(1, attrs=attrs))

    def test_error_and_uint_validation(self):
        self.assertEqual(s.error_code({s.ERROR_CODE: b'\0\0\4\x26stale'}), 438)
        for value in (b'', b'\0\0\0\1', b'\0\0\4\xff'):
            with self.assertRaises(ValueError):
                s.error_code({s.ERROR_CODE: value})
        with self.assertRaises(ValueError):
            s.number(b'\0')


class EchoTests(unittest.TestCase):
    def setUp(self):
        self.payload = b'RLQ1' + bytes(16) + bytes(range(44))

    def test_byte_comparison_id_and_duplicates(self):
        self.assertEqual(classify(self.payload, self.payload, set()), 'verified')
        self.assertEqual(classify(self.payload[:-1] + b'x', self.payload, set()), 'mismatch')
        self.assertEqual(classify(self.payload + b'x', self.payload, set()), 'mismatch')
        self.assertEqual(classify(b'RLQ1' + b'x' * 60, self.payload, set()), 'foreign')
        self.assertEqual(classify(b'bad', self.payload, set()), 'foreign')
        self.assertEqual(classify(self.payload, self.payload, {payload_id(self.payload)}), 'duplicate')

    def test_nearest_rank(self):
        self.assertEqual(percentile(list(range(1, 21)), 50), 10)
        self.assertEqual(percentile(list(range(1, 21)), 95), 19)
        self.assertIsNone(percentile([], 95))

    def test_echo_timeout_and_cancel_balance(self):
        from relaylab.cli import echo
        for error, name in ((TimeoutError(), 'timeout'), (Stopped(), 'cancelled')):
            report = dict(echo_sent=0, payload_bytes_sent=0, echo_timeout=0,
                          echo_cancelled=0, echo_records=[])
            a, b = Mock(), Mock()
            a.send_data.return_value = 0
            a.budget.deadline = 100
            b.data.side_effect = error
            try:
                echo(a, b, self.payload, report, set(), set())
            except Stopped:
                pass
            self.assertEqual(report['echo_sent'], report['echo_' + name])
            b.send_data.assert_not_called()


class SafetyTests(unittest.TestCase):
    def test_target_rejected_before_dns(self):
        for address in ('8.8.8.8', '127.0.0.1', '224.0.0.1', '0.0.0.0'):
            with patch('socket.getaddrinfo') as dns, self.assertRaises(ValueError):
                resolve_server('example.org', address)
            dns.assert_not_called()

    def test_dns_exactly_one_allowed_ipv4(self):
        with patch('socket.getaddrinfo', return_value=[(0, 0, 0, '', ('172.30.0.2', 3478))]):
            self.assertEqual(resolve_server('coturn', '172.30.0.2'), ('172.30.0.2', 3478))
        with patch('socket.getaddrinfo', return_value=[(0, 0, 0, '', ('8.8.8.8', 3478))]):
            with self.assertRaises(ValueError):
                resolve_server('coturn', '172.30.0.2')

    def test_budget_reserve_cleanup_and_size(self):
        budget, sock = Budget(limit=120), Mock()
        budget.count = 20
        with self.assertRaises(Stopped):
            budget.send(sock, b'x')
        sock.send.assert_not_called()
        budget.cleanup()
        budget.send(sock, b'x')
        self.assertEqual(budget.count, 21)
        with self.assertRaises(ValueError):
            budget.send(sock, bytes(1201))

    def test_cancel_deadline_and_cleanup(self):
        budget = Budget()
        budget.stop = True
        with self.assertRaises(Stopped):
            budget.check()
        budget.cleanup()
        budget.check()
        budget.deadline = 0
        with self.assertRaises(Stopped):
            budget.check()

    def test_limiter_no_burst_or_catchup(self):
        clock = [10.0]
        sock = Mock()
        with patch('time.monotonic', side_effect=lambda: clock[0]), \
             patch('time.sleep', side_effect=lambda delay: clock.__setitem__(0, clock[0] + delay)):
            budget = Budget(rate=5)
            budget.send(sock, b'x')
            budget.send(sock, b'x')
            self.assertAlmostEqual(clock[0], 10.2)
            clock[0] = 15
            budget.send(sock, b'x')
            budget.send(sock, b'x')
            self.assertAlmostEqual(clock[0], 15.2)

    def test_parameter_limits_and_dry_run_no_socket(self):
        with patch('socket.socket') as socket:
            self.assertEqual(main(['--dry-run']), 0)
        socket.assert_not_called()
        with self.assertRaises(SystemExit):
            main(['--rate', '21', '--dry-run'])


class TransactionTests(unittest.TestCase):
    def client(self):
        # Socket is replaced only for unit tests; this is not a coturn test.
        with patch('socket.socket'):
            client = Client('A', ('172.30.0.2', 3478), 'student', 'test-only', Budget(20), [])
        client.budget.send = Mock()
        return client

    def test_401_438_new_ids_and_integrity(self):
        client = self.client()
        ids = []

        def response(_deadline):
            packet = client.budget.send.call_args.args[1]
            tid = packet[8:20]
            ids.append(tid)
            step = len(ids)
            attrs = [(s.REALM, b'lab'), (s.NONCE, b'nonce')]
            if step < 3:
                code = 401 if step == 1 else 438
                attrs.append((s.ERROR_CODE, bytes([0, 0, 4, code % 100])))
                return s.encode(s.ALLOCATE, s.ERROR, attrs, key=client.key, tid=tid)
            return s.encode(s.ALLOCATE, s.SUCCESS, key=client.key, tid=tid)

        client.receive = response
        client.request(s.ALLOCATE)
        self.assertEqual(len(set(ids)), 3)
        self.assertTrue(client.possible)

    def test_438_retry_is_bounded_and_redirect_denied(self):
        for code in (438, 300):
            client = self.client()
            client.key, client.realm, client.nonce = b'key', b'lab', b'nonce'

            def response(_deadline):
                tid = client.budget.send.call_args.args[1][8:20]
                attrs = [(s.ERROR_CODE, bytes([0, 0, code // 100, code % 100])),
                         (s.REALM, b'lab'), (s.NONCE, b'nonce')]
                return s.encode(s.ALLOCATE, s.ERROR, attrs, key=client.key, tid=tid)

            client.receive = response
            with self.assertRaises(TurnError):
                client.request(s.ALLOCATE)
            self.assertEqual(client.budget.send.call_count, 2 if code == 438 else 1)

    def test_retransmit_same_id(self):
        client = self.client()
        client.receive = Mock(side_effect=TimeoutError())
        with self.assertRaises(TimeoutError):
            client.request(s.BINDING, authenticated=False)
        packets = [call.args[1] for call in client.budget.send.call_args_list]
        self.assertEqual(len(packets), 3)
        self.assertEqual(len(set(packets)), 1)

    def test_correlation_ignores_wrong_id_and_method(self):
        client = self.client()
        step = [0]

        def response(_deadline):
            step[0] += 1
            tid = client.budget.send.call_args.args[1][8:20]
            if step[0] == 1:
                return s.encode(s.BINDING, s.SUCCESS, tid=b'x' * 12)
            return s.encode(s.ALLOCATE if step[0] == 2 else s.BINDING, s.SUCCESS, tid=tid)

        client.receive = response
        client.request(s.BINDING, authenticated=False)
        self.assertEqual((client.late, client.invalid), (1, 1))

    def test_permission_and_refresh(self):
        client = self.client()
        client.request = Mock(return_value={s.LIFETIME: s.uint(42)})
        client.permission(('172.30.0.2', 49161))
        self.assertEqual(client.request.call_args.args[0], s.PERMISSION)
        client.refresh()
        self.assertEqual(client.lifetime, 42)
        client.possible = True
        client.request.side_effect = TurnError(437)
        client.refresh(0)
        self.assertFalse(client.possible)
        with self.assertRaises(ValueError):
            client.permission(('8.8.8.8', 49161))


if __name__ == '__main__':
    unittest.main()
