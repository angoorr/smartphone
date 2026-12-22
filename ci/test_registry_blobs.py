from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import json
import tempfile

from check_registry_blobs import audit, sample_blob
from runtime_layers import ZSTD


class Sample(BytesIO):
    def __init__(self, status=206, declared="bytes 5-5/11", body=b"x", encoding="identity"):
        super().__init__(body)
        self.status = status
        self.headers = {"Content-Range": declared, "Content-Encoding": encoding}


class RegistryProbeTests(TestCase):
    def test_accepts_only_the_requested_range_and_keeps_bearer_off_redirects(self):
        with patch("check_registry_blobs.urlopen", return_value=Sample()) as fetch:
            sample_blob("owner/image", "fixture", "sha256:" + "a"*64, 11, 5)
        req = fetch.call_args.args[0]
        self.assertEqual(req.headers["Range"], "bytes=5-5")
        self.assertNotIn("Authorization", req.headers)
        self.assertEqual(req.unredirected_hdrs["Authorization"], "Bearer fixture")

    def test_rejects_wrong_status_range_body_or_encoding(self):
        for sample in (Sample(200), Sample(declared="bytes 5-5/12"),
                       Sample(body=b""), Sample(body=b"xx"), Sample(encoding="gzip")):
            with self.subTest(sample=sample), patch("check_registry_blobs.urlopen", return_value=sample):
                with self.assertRaisesRegex(ValueError, "one-byte HTTP 206"):
                    sample_blob("owner/image", "fixture", "sha256:" + "a"*64, 11, 5)

    def test_audit_includes_start_middle_end_and_handles_a_tiny_layer(self):
        layer = lambda char, size: {"digest": f"sha256:{char*64}", "mediaType": ZSTD, "size": size}
        with tempfile.TemporaryDirectory() as folder:
            manifest = Path(folder) / "manifest.json"
            manifest.write_text(json.dumps({"layers": [layer("a", 11), layer("b", 1)]}), encoding="utf-8")
            with patch("check_registry_blobs.registry_token", return_value="fixture"), patch("check_registry_blobs.sample_blob"):
                self.assertEqual([(item["size"], item["position"]) for item in audit("owner/image", manifest)["samples"]],
                                 [(11, 1), (11, 5), (11, 10), (1, 0)])
