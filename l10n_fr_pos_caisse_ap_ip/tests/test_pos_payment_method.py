from unittest.mock import patch

from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from ..models import pos_payment_method


@tagged("post_install", "-at_install")
class TestCaisseAPIP(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.eur = cls.env.ref("base.EUR")
        cls.payment_method = cls.env["pos.payment.method"].create(
            {
                "name": "Caisse AP test terminal",
                "type": "bank",
                "payment_method_type": "terminal",
                "payment_provider": "fr-caisse_ap_ip",
                "fr_caisse_ap_ip_address": "terminal.invalid",
                "fr_caisse_ap_ip_port": 8888,
            }
        )

    def setUp(self):
        super().setUp()
        socket_patch = patch.object(pos_payment_method.socket, "create_connection")
        self.connect = socket_patch.start()
        self.addCleanup(socket_patch.stop)
        self.socket = self.connect.return_value.__enter__.return_value

    def _send_payment(self, amount=12.34):
        return self.env["pos.payment.method"].fr_caisse_ap_ip_send_payment(
            {
                "amount": amount,
                "currency_id": self.eur.id,
                "payment_method_id": self.payment_method.id,
                "timeout": 180000,
            }
        )

    def test_wire_amount_and_action(self):
        self.socket.recv.return_value = b"AE00201AF00204"
        for amount, wire_amount, wire_action in (
            (0.01, b"CB0011", b"CD0010"),
            (1.15, b"CB003115", b"CD0010"),
            (-12.34, b"CB0041234", b"CD0011"),
        ):
            with self.subTest(amount=amount):
                self.socket.send.reset_mock()
                self._send_payment(amount)
                self.socket.send.assert_called_once()
                frame = self.socket.send.call_args.args[0]
                self.assertTrue(frame.startswith(b"CZ0040300"))
                self.assertIn(wire_action + wire_amount, frame)

    @mute_logger(pos_payment_method.__name__)
    def test_invalid_amount_does_not_open_socket(self):
        for amount in (0, 10_000_000_000):
            with self.subTest(amount=amount):
                response = self._send_payment(amount)
                self.assertEqual(response["payment_status"], "issue")
                self.assertTrue(response["error_message"])
        self.connect.assert_not_called()

    def test_accepted_payment_with_padded_amount_and_receipt(self):
        self.socket.recv.return_value = (
            b"AE00210CA00201CB012000000001234CD0010CE003978AA006123456CC00300BCI0012"
        )
        response = self._send_payment()
        self.connect.assert_called_once_with(("terminal.invalid", 8888), timeout=177)
        self.socket.recv.assert_called_once_with(pos_payment_method.BUFFER_SIZE)
        self.assertEqual(response["payment_status"], "success")
        self.assertEqual(response["transaction_id"], "AA-123456|CD-0")
        self.assertIn("CB sans contact", response["ticket"])
        self.assertIn("sans contact", response["card_type"])

    def test_declined_payment_without_success_tags(self):
        self.socket.recv.return_value = b"AE00201AF00204"
        response = self._send_payment()
        self.assertEqual(response["payment_status"], "failure")
        self.assertIn("Refusée", response["error_message"])

    def test_protocol_errors(self):
        for frame, message in (
            (b"", "Empty answer"),
            (b"AE002XX", "AE=XX"),
            (b"AE00210", "is required"),
            (b"AE00210CA00202CB0041234CD0010CE003978", "(CA)"),
            (b"AE00210CA00201CB0049999CD0010CE003978", "(CB)"),
        ):
            with self.subTest(frame=frame):
                self.socket.recv.return_value = frame
                response = self._send_payment()
                self.assertEqual(response["payment_status"], "issue")
                self.assertIn(message, response["error_message"])

    @mute_logger(pos_payment_method.__name__)
    def test_socket_timeout(self):
        self.connect.side_effect = TimeoutError("simulated timeout")
        response = self._send_payment()
        self.assertEqual(response["payment_status"], "issue")
        self.assertIn("simulated timeout", response["error_message"])
        self.socket.send.assert_not_called()

    @mute_logger(pos_payment_method.__name__)
    def test_non_ascii_response(self):
        self.socket.recv.return_value = b"\xff"
        response = self._send_payment()
        self.assertEqual(response["payment_status"], "issue")
        self.assertIn("Failure in the connection", response["error_message"])
