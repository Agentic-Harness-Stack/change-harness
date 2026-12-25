from __future__ import annotations

import io
import importlib.util
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "ops" / "collect_reviewer_attestations.py"
SPEC = importlib.util.spec_from_file_location("collector_redirect_test", SCRIPT)
assert SPEC and SPEC.loader
collector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collector)


def _zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("attestation.json", "{}")
    return buf.getvalue()


class RedirectAuthStripTests(unittest.TestCase):
    def test_authorization_not_forwarded_to_cross_origin_artifact_redirect(self) -> None:
        seen = {}
        zip_payload = _zip_bytes()

        class BlobHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen["blob_auth"] = self.headers.get("Authorization")
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(len(zip_payload)))
                self.end_headers()
                self.wfile.write(zip_payload)

            def log_message(self, *args):
                pass

        blob = ThreadingHTTPServer(("127.0.0.1", 0), BlobHandler)
        blob_port = blob.server_address[1]
        thread = threading.Thread(target=blob.serve_forever, daemon=True)
        thread.start()

        class ApiHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen["api_auth"] = self.headers.get("Authorization")
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{blob_port}/blob")
                self.end_headers()

            def log_message(self, *args):
                pass

        api = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
        api_port = api.server_address[1]
        api_thread = threading.Thread(target=api.serve_forever, daemon=True)
        api_thread.start()
        try:
            client = collector.GitHubActionsClient(
                repo="acme/demo", token="secret-token", api_url=f"http://127.0.0.1:{api_port}"
            )
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                client.download_artifact_zip(1, Path(tmp))
                self.assertTrue((Path(tmp) / "attestation.json").is_file())
        finally:
            api.shutdown()
            api.server_close()
            blob.shutdown()
            blob.server_close()
        self.assertEqual(seen.get("api_auth"), "Bearer secret-token")
        self.assertIsNone(seen.get("blob_auth"))


if __name__ == "__main__":
    unittest.main()
