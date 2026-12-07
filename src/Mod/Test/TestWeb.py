# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

try:
    import Web
except ImportError:
    Web = None


@unittest.skipIf(Web is None, "Web module is not available")
class TestWebServer(unittest.TestCase):
    def test_non_local_address_needs_a_firewall(self):
        # Received text is run as Python, so only a registered firewall may open the port
        with self.assertRaises(RuntimeError):
            Web.startServer("0.0.0.0", 0)

    def test_loopback_does_not_need_a_firewall(self):
        address, port = Web.startServer("127.0.0.1", 0)
        self.addCleanup(Web.stopServer, port)
        self.assertEqual(address, "127.0.0.1")
        self.assertGreater(port, 0)

    def test_stop_server_closes_the_port(self):
        import socket

        address, port = Web.startServer("127.0.0.1", 0)
        Web.stopServer(port)
        sock = socket.socket()
        sock.settimeout(2)
        with self.assertRaises(OSError):
            sock.connect((address, port))
        sock.close()

    def test_stop_unknown_server_raises(self):
        with self.assertRaises(RuntimeError):
            Web.stopServer(1)
