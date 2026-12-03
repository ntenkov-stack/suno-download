"""Offline tests: a fake Suno (API + site + two CDNs) on localhost."""
import http.server
import json
import os
import sys
import tempfile
import threading
import unittest

PID = "f12673e6-2eda-42a2-92bf-71eabc64e256"
A = "11111111-1111-1111-1111-111111111111"
B = "22222222-2222-2222-2222-222222222222"
MP3 = b"ID3" + b"\x00" * 40000
STATE = {"api": "ok"}


class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if p.startswith(f"/api/playlist/{PID}/"):
            if STATE["api"] != "ok":
                return self.send(401, b'{"detail":"Unauthorized"}', "application/json")
            page = int(p.split("page=")[1])
            clips = [{"clip": {"id": A, "title": "Song: One", "audio_url": "https://x/a.m3u8"}}] if page == 1 \
                else [{"clip": {"id": B, "title": "Song Two"}}]
            return self.send(200, json.dumps({"name": "My List", "num_total_results": 2,
                                              "playlist_clips": clips}).encode(), "application/json")
        if p == f"/site/playlist/{PID}":
            body = (f'<html><title>My List | Suno</title><script>self.__next_f.push([1,"'
                    f'{{\\"clip\\":{{\\"id\\":\\"{A}\\",\\"title\\":\\"Song: One\\"}}}}'
                    f' <a href=\\"/song/{B}\\">"])</script></html>')
            return self.send(200, body.encode(), "text/html")
        if p.startswith("/cdn1/"):
            return self.send(200, b"<html>blocked</html>", "text/html")
        if p in (f"/cdn2/{A}.mp3", f"/cdn2/{B}.mp3"):
            return self.send(200, MP3, "audio/mpeg")
        self.send(404, b"nf", "text/plain")


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{cls.srv.server_port}"
        os.environ.update(SUNO_API=base + "/api", SUNO_SITE=base + "/site",
                          SUNO_CDNS=f"{base}/cdn1,{base}/cdn2", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import suno_dl
        cls.m = suno_dl
        suno_dl.time.sleep = lambda s: None

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def run_dl(self):
        out = tempfile.mkdtemp()
        logs = []
        ok, total = self.m.download_link(f"https://suno.com/playlist/{PID}", out, log=logs.append)
        files = sorted(os.listdir(os.path.join(out, "My List")))
        return ok, total, files, logs, out

    def test_api_path_with_paging_and_cdn_fallback(self):
        STATE["api"] = "ok"
        ok, total, files, logs, _ = self.run_dl()
        self.assertEqual((ok, total), (2, 2), logs)
        self.assertEqual(files, ["01. Song_ One [11111111].mp3", "02. Song Two [22222222].mp3"])

    def test_html_fallback_when_api_closed(self):
        STATE["api"] = "closed"
        ok, total, files, logs, _ = self.run_dl()
        self.assertEqual((ok, total), (2, 2), logs)
        self.assertIn("01. Song_ One [11111111].mp3", files)
        self.assertTrue(any("API недоступно" in l for l in logs))

    def test_skip_existing_and_no_html_saved_as_mp3(self):
        STATE["api"] = "ok"
        _, _, _, _, out = self.run_dl()
        logs = []
        self.m.download_link(f"https://suno.com/playlist/{PID}", out, log=logs.append)
        self.assertEqual(sum("уже есть" in l for l in logs), 2)
        for f in os.listdir(os.path.join(out, "My List")):
            with open(os.path.join(out, "My List", f), "rb") as fh:
                self.assertEqual(fh.read(3), b"ID3")

    def test_parse_link(self):
        self.assertEqual(self.m.parse_link(f"https://suno.com/playlist/{PID}?sh=x"), ("playlist", PID))
        self.assertEqual(self.m.parse_link(f"https://suno.com/song/{A}"), ("song", A))
        with self.assertRaises(ValueError):
            self.m.parse_link("https://example.com/")


if __name__ == "__main__":
    unittest.main()
