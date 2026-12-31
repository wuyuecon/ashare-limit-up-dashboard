"""行业看板入口：成功跳转、启动失败提示与启动参数。"""
from http.server import ThreadingHTTPServer
from pathlib import Path
import subprocess
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

import server


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class IndustryLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(('127.0.0.1', 0), server.handler(None))
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.http.server_port}/industry'
        cls.opener = build_opener(ProxyHandler({}), NoRedirect())

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()

    def test_launch_then_redirect_to_industry(self):
        with patch('server.ensure_industry') as start:
            with self.assertRaises(HTTPError) as caught:
                self.opener.open(self.url, timeout=3)
            with caught.exception as response:
                self.assertEqual(response.code, 303)
                self.assertEqual(response.headers['Location'], 'http://127.0.0.1:8765/')
                self.assertEqual(response.headers['Cache-Control'], 'no-store')
            start.assert_called_once()

    def test_launcher_failure_returns_readable_help(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired('launcher', 20),
                      subprocess.CalledProcessError(1, 'launcher')):
            with self.subTest(error=type(error).__name__), patch('server.ensure_industry', side_effect=error):
                with self.assertRaises(HTTPError) as caught:
                    self.opener.open(self.url, timeout=3)
                with caught.exception as response:
                    self.assertEqual(response.code, 503)
                    self.assertIn('启动实时看板.cmd', response.read().decode('utf-8'))

    def test_reuses_original_launcher_without_opening_browser(self):
        with patch('server.subprocess.run') as run:
            server.ensure_industry()
        args, kwargs = run.call_args
        self.assertEqual(Path(args[0][1]), server.ROOT.parent / '日内行业看板/workspace/scripts/launch_dashboard.py')
        self.assertEqual(args[0][-1], '--no-browser')
        self.assertEqual(kwargs['cwd'], server.ROOT.parent / '日内行业看板')
        self.assertTrue(kwargs['check'])
        self.assertEqual(kwargs['timeout'], 20)


if __name__ == '__main__':
    unittest.main()
