import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from codexhub.db import init_db
from codexhub.webapp import make_server


class TestWebApp(unittest.TestCase):
    def test_web_smoke(self) -> None:
        tmp_db = Path('data') / 'test_web.sqlite3'
        if tmp_db.exists():
            tmp_db.unlink()
        init_db(tmp_db)

        httpd = make_server(tmp_db, '127.0.0.1', 0)
        host, port = httpd.server_address[0], httpd.server_address[1]

        t = threading.Thread(target=httpd.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        t.start()
        try:
            conn = HTTPConnection(host, port, timeout=2)

            conn.request('GET', '/')
            r = conn.getresponse()
            body = r.read().decode('utf-8', errors='replace')
            self.assertEqual(r.status, 200)
            self.assertIn('codexhub', body)

            conn.request('GET', '/api/sessions?limit=5')
            r2 = conn.getresponse()
            self.assertEqual(r2.status, 200)
            b2 = r2.read().decode('utf-8', errors='replace').lower()
            self.assertIn('"ok": true', b2)
            self.assertIn('"sessions"', b2)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == '__main__':
    unittest.main()