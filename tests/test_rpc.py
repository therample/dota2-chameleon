"""No connection to Discord is required for these checks."""
import asyncio
import threading
import unittest
from unittest.mock import Mock, patch

from chameleon.rpc import DiscordRPC


class DiscordTests(unittest.TestCase):
    def test_failed_connection_closes_client_immediately(self):
        client = Mock()
        client.connect.side_effect = OSError("pipe missing")
        rpc = DiscordRPC(lambda _: client)
        with self.assertRaises(OSError):
            rpc._send("test")
        client.close.assert_called_once()
        self.assertIsNone(rpc._rpc)

    def test_missing_ipc_leaves_no_open_loops(self):
        try:
            import pypresence.baseclient as base
        except ImportError:
            self.skipTest("pypresence not installed")
        loops = []
        new_loop = asyncio.new_event_loop

        def track():
            loop = new_loop()
            loops.append(loop)
            return loop

        rpc = DiscordRPC(retry_interval=0.005)
        failed = threading.Event()

        def no_ipc(*args):
            if len(loops) >= 5:
                failed.set()
            return None

        with patch.object(base, "get_ipc_path", no_ipc), patch.object(asyncio, "new_event_loop", track):
            try:
                rpc.configure(True)
                self.assertTrue(failed.wait(3))
            finally:
                self.assertTrue(rpc.stop())
        self.assertTrue(all(loop.is_closed() for loop in loops))
        self.assertIsNone(rpc._rpc)

    def test_latest_state_wins_and_worker_owns_shutdown(self):
        entered, release = threading.Event(), threading.Event()
        client = Mock()
        owners = []

        def send(**kw):
            owners.append(threading.get_ident())
            entered.set()
            release.wait(2)

        client.update.side_effect = send
        client.close.side_effect = lambda: owners.append(threading.get_ident())
        rpc = DiscordRPC(lambda _: client)
        rpc.set_page("heroes")
        rpc.set_page("hero", "Lina")
        rpc.configure(True)
        try:
            self.assertTrue(entered.wait(2))
            self.assertFalse(rpc.stop(timeout=0))
            client.close.assert_not_called()
        finally:
            release.set()
            self.assertTrue(rpc.stop())
        self.assertEqual(client.update.call_args.kwargs["state"], "Dressing Lina")
        self.assertEqual(owners, [rpc._thread.ident] * 2)
