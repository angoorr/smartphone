"""Fixture checks for the exact-release llama.cpp installer."""
import io
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from install_llama import install, unpack_libraries


def make_archive(path, files):
    with tarfile.open(path, "w:gz") as archive:
        for name, payload in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(payload)
            archive.addfile(member, io.BytesIO(payload))


class LlamaReleaseTests(unittest.TestCase):
    def test_server_and_cuda_libraries_are_staged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_archive(root / "server", {"payload/llama-server": b"server", "payload/libggml-cuda.so": b"backend",
                                         "payload/llama-cli": b"exclude"})
            make_archive(root / "cudart", {"payload/libcudart.so.12": b"runtime"})
            release = {"assets":[{"name":"server"},{"name":"cudart"}]}
            target = root / "install"
            install(release, target, lambda row, path: shutil.copyfile(root/row["name"], path))
            self.assertEqual({p.name for p in (target/"lib").iterdir()},
                             {"llama-server","libggml-cuda.so","libcudart.so.12"})
            self.assertIn('exec /opt/llama/lib/llama-server "$@"', (target/"bin/llama-server").read_text())

    def test_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_archive(root/"archive", {"../libggml-cuda.so": b"must reject"})
            with self.assertRaisesRegex(ValueError, "Invalid llama.cpp archive path"):
                unpack_libraries(root/"archive", root)
            self.assertFalse((root/"libggml-cuda.so").exists())

    def test_duplicate_library_cannot_override_existing_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_archive(root/"archive", {"a/libggml-cuda.so": b"first", "b/libggml-cuda.so": b"second"})
            with self.assertRaisesRegex(ValueError, "Duplicate llama.cpp file"):
                unpack_libraries(root/"archive", root)
            self.assertEqual((root/"libggml-cuda.so").read_bytes(), b"first")


if __name__ == "__main__":
    unittest.main()
