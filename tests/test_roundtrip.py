import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from server import make_server
from worker import api

ROOT = pathlib.Path(__file__).resolve().parents[1]


class RoundTrip(unittest.TestCase):
    def test_cpu_review(self):
        with tempfile.TemporaryDirectory() as tmp, make_server(0, tmp + '/test.db') as httpd:
            url = f"http://127.0.0.1:{httpd.server_port}"
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            def cli(*args):
                subprocess.run([sys.executable, 'worker.py', '--url', url, *args],
                               cwd=ROOT, check=True, timeout=15)
            try:
                cli('post', 'examples/research.md')
                for action in ('reopen', 'accept'):
                    cli('run', '--harness', 'demo')
                    row, = api(url)
                    self.assertEqual(row['status'], 'review')
                    self.assertIn('13.000', row['findings'])
                    self.assertIn('1.563', row['findings'])
                    api(url, f"/{row['id']}/{action}", message='Independent repeat')
                self.assertEqual(api(url)[0]['status'], 'accepted')
            finally:
                httpd.shutdown()
                thread.join()
