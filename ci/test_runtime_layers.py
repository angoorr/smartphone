import json
from pathlib import Path
import runpy
import tempfile
import unittest

from runtime_layers import PAYLOAD_TARGET_BYTES, ZSTD, runtime_key, verify_cuda, verify_reuse


class RuntimeInputs(unittest.TestCase):
    def test_release_recipe_adds_only_combined_project_overlay(self):
        dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
        def instructions(stage):
            body = dockerfile.split(stage + "\n", 1)[1].split("\nFROM ", 1)[0]
            return [line for line in body.splitlines() if line and not line.startswith("#")]

        self.assertEqual(
            [line.split(maxsplit=1)[0] for line in instructions("FROM ${RUNTIME_BASE} AS app-base")],
            ["ENV", "EXPOSE", "ENTRYPOINT"],
        )
        self.assertEqual(
            instructions("FROM app-base AS production"),
            ["COPY --from=release-files / /"],
        )
        self.assertEqual(instructions("FROM production AS final"), [])

    def test_companion_files_bias_the_fourth_payload(self):
        split = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/split_runtime.py"))
        split["partition"].__globals__["estimated_bytes"] = lambda file, size: size
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "venv"
            groups = Path(tmp) / "groups"
            root.mkdir()
            for name, mib in (("largest.so", 24), ("another.so", 22), ("third.so", 20), ("keep.py", 0)):
                with (root / name).open("wb") as file:
                    file.truncate(mib * 1024 * 1024)
            sizes = split["partition"](root, groups, companion_bytes=30 * 1024 * 1024)
            self.assertEqual(sizes, [24 * 1024**2, 22 * 1024**2, 20 * 1024**2, 30 * 1024**2])
            self.assertTrue((root / "largest.so").is_file())
            self.assertTrue((groups / "0/another.so").is_file())
            self.assertTrue((groups / "1/third.so").is_file())
            self.assertTrue((root / "keep.py").is_file())
            self.assertEqual(list((groups / "2").iterdir()), [])

    def test_partition_keeps_linked_files_together_and_payloads_reconstruct(self):
        split = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/split_runtime.py"))
        split["partition"].__globals__["estimated_bytes"] = lambda file, size: size
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "venv"
            groups = Path(tmp) / "groups"
            (root / "lib").mkdir(parents=True)
            for name, size in (("a.so", 40), ("b.so", 32), ("c.so", 28), ("d.so", 27)):
                with (root / "lib" / name).open("wb") as file:
                    file.write(name.encode())
                    file.truncate(size * 1024**2)
            (root / "lib/c.alias.so").hardlink_to(root / "lib/c.so")
            (root / "keep.py").write_text("keep", encoding="utf-8")
            def inventory(directory):
                result = {}
                for file in directory.rglob("*"):
                    if file.is_file():
                        with file.open("rb") as stream:
                            result[file.relative_to(directory)] = (file.stat().st_size, stream.read(8))
                return result
            expected = inventory(root)
            sizes = split["partition"](root, groups, companion_bytes=8 * 1024**2)
            self.assertTrue(all(sizes))
            reconstructed = {}
            for directory in [root, *sorted(groups.iterdir())]:
                part = inventory(directory)
                self.assertFalse(part.keys() & reconstructed.keys())
                self.assertEqual(Path("lib/c.so") in part, Path("lib/c.alias.so") in part)
                reconstructed.update(part)
            self.assertEqual(reconstructed, expected)

    def test_project_only_edits_keep_the_runtime_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "custom_nodes").mkdir()
            (root / "scripts").mkdir()
            runtime_input = root / "scripts/install.py"
            runtime_input.write_text("base")
            (root / ".dockerignore").write_text("__pycache__")
            (root / "custom_nodes/node.py").write_text("extension")
            dockerfile = root / "Dockerfile"
            recipe = b"FROM alpine AS runtime-base\nRUN --mount=type=bind,source=scripts/install.py,target=/tmp/install.py true"
            boundary = b"\nFROM scratch AS project-files\n"
            dockerfile.write_bytes(recipe + boundary + b"COPY workflows/ /workflows/")
            initial = runtime_key(root)
            dockerfile.write_bytes(recipe + boundary + b"COPY project/ /project/")
            self.assertEqual(initial, runtime_key(root))
            runtime_input.write_text("updated base")
            self.assertNotEqual(initial, runtime_key(root))
            runtime_input.write_text("base")
            (root / ".dockerignore").write_text("")
            self.assertNotEqual(initial, runtime_key(root))


class LayerReuse(unittest.TestCase):
    @staticmethod
    def manifest(path, layers):
        path.write_text(json.dumps({"schemaVersion": 2, "layers": [
            {"digest": f"sha256:{char * 64}", "size": size, "mediaType": ZSTD} for char, size in layers
        ]}))
        return path

    def test_release_must_preserve_runtime_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = [("f", 10), ("a", 100), ("b", 180), ("c", 200), ("d", 250), ("e", 270)]
            project = [("0", 7)]
            base = self.manifest(root / "base.json", runtime)
            candidate = root / "candidate.json"
            stats = verify_reuse(base, self.manifest(candidate, runtime + project))
            self.assertEqual(stats["runtime_compressed_bytes"], 1010)
            self.assertEqual([item["compressed_bytes"] for item in stats["payload_layers"]], [180, 200, 250, 270])
            self.assertEqual(stats["largest_payload_compressed_bytes"], 270)
            self.assertTrue(stats["payload_target_met"])
            oversize = [*runtime[:-1], ("e", PAYLOAD_TARGET_BYTES + 1)]
            bigger_base = self.manifest(root / "bigger.json", oversize)
            self.assertFalse(verify_reuse(bigger_base, self.manifest(candidate, oversize + project))["payload_target_met"])
            self.assertEqual(stats["release_overlay_compressed_bytes"], 7)
            self.assertEqual(stats["layers_above_cuda"], 6)
            for changed in [list(reversed(runtime)), [*runtime[:-1], ("e", 250)], [*runtime[:-1], ("d", 251)]]:
                with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "ordered base layer"):
                    verify_reuse(base, self.manifest(candidate, changed + project))
            with self.assertRaisesRegex(ValueError, "exactly one"):
                verify_reuse(base, self.manifest(candidate, runtime + project + [("e", 190)]))

    def test_cuda_prefix_count_and_zstd(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cuda = root / "cuda-config.json"
            base = root / "runtime-config.json"
            prefix = ["sha256:" + "0" * 64]
            additions = ["sha256:" + c * 64 for c in "12345"]
            manifest = self.manifest(root / "manifest.json", [(c, 100) for c in "012345"])
            cuda.write_text(json.dumps({"rootfs": {"diff_ids": prefix}}))
            base.write_text(json.dumps({"rootfs": {"diff_ids": prefix + additions}}))
            self.assertEqual(verify_cuda(cuda, base, manifest), 1)
            base.write_text(json.dumps({"rootfs": {"diff_ids": additions + prefix}}))
            with self.assertRaisesRegex(ValueError, "uncompressed CUDA"):
                verify_cuda(cuda, base, manifest)
            base.write_text(json.dumps({"rootfs": {"diff_ids": prefix + additions[:-1]}}))
            with self.assertRaisesRegex(ValueError, "five runtime"):
                verify_cuda(cuda, base, manifest)
            base.write_text(json.dumps({"rootfs": {"diff_ids": prefix + additions}}))
            data = json.loads(manifest.read_text())
            data["layers"][0]["mediaType"] = "application/vnd.oci.image.layer.v1.tar+gzip"
            manifest.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "OCI zstd"):
                verify_cuda(cuda, base, manifest)


if __name__ == "__main__":
    unittest.main()
