"""Exercise the workspace boundary without running queues or contacting a provider."""
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from server import app, image_provider, video_provider
from server.context import Context


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def workspace(self, name):
        root = self.root / name
        root.mkdir()
        context = Context(root)
        self.addCleanup(context.close)
        return context

    @patch.dict(os.environ, {'MANJU_GLOBALROUTER_API_KEY': ''})
    @patch.object(video_provider, 'build_opener')
    def test_workspaces_use_separate_keys_and_reload_changes(self, opener):
        first, second = self.workspace('first'), self.workspace('second')
        # Synthetic fixtures only. No credentials from the host are read.
        with patch.object(video_provider, 'KEY_FILE', self.root / 'absent'):
            for ctx, fixture in [(first, 'fixture-one'), (second, 'fixture-two'), (first, 'fixture-three')]:
                ctx.save_video_key({'apiKey': fixture})
                opener.return_value.open.return_value = BytesIO(b'{"data":[]}')
                ctx.providers['video'].capability()
                request = opener.return_value.open.call_args.args[0]
                self.assertEqual(request.get_header('Authorization'), 'Bearer ' + fixture)
                self.assertIs(ctx.providers, ctx.worker.providers)
            self.assertEqual(opener.return_value.open.call_count, 3)

    @patch.object(image_provider.subprocess, 'Popen')
    def test_image_engines_are_lazy_and_owned_by_their_workspace(self, popen):
        first, second = self.workspace('first'), self.workspace('second')
        popen.assert_not_called()
        processes = [Mock(), Mock()]
        popen.side_effect = processes
        for ctx, process, port in zip((first, second), processes, (41001, 41002)):
            process.stdout.readline.return_value = str(port)
            process.poll.return_value = None
            for _ in range(2):
                self.assertEqual(ctx.providers['image'].port(), port)
            self.assertEqual(popen.call_args.args[0][-1], str(ctx.root))
        first.close()
        first.close()
        processes[0].wait.assert_called_once()
        processes[1].wait.assert_not_called()
        self.assertEqual(popen.call_count, 2)

    def test_partial_start_rolls_back_and_rejects_restart(self):
        ctx = self.workspace('partial')
        ctx.worker = Mock()
        ctx.enhancements = Mock()
        ctx.enhancements.start.side_effect = RuntimeError('unavailable')
        with self.assertRaisesRegex(RuntimeError, 'unavailable'):
            ctx.start_workers()
        ctx.worker.close.assert_called_once()
        ctx.enhancements.close.assert_not_called()
        self.assertTrue(ctx.remix.stop.is_set())
        with self.assertRaisesRegex(RuntimeError, '关闭'):
            ctx.start_workers()

    def test_embedded_server_lifetime(self):
        self.assertIs(app.Context, Context)
        injected = {'image': Mock()}
        with app.create_server(0, self.root, providers=injected) as server:
            ctx = server.context
            self.assertIs(ctx.providers, injected)
            self.assertFalse(ctx.worker.thread.is_alive())
            self.assertFalse(ctx.enhancements.thread.is_alive())
            ctx.worker, ctx.enhancements = Mock(), Mock()
            ctx.start_workers()
            ctx.start_workers()
        server.server_close()
        for service in (ctx.worker, ctx.enhancements):
            service.start.assert_called_once()
            service.close.assert_called_once()
        self.assertTrue(ctx.remix.stop.is_set())
        injected['image'].close.assert_not_called()
