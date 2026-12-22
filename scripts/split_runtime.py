"""Balance four OCI payloads without changing the assembled runtime files."""
from collections import defaultdict
from pathlib import Path
import shutil
import zlib

MIB = 1024**2
SAMPLE_BYTES = 64 * 1024
MOVABLE_BYTES = 16 * MIB


def estimated_bytes(path, size):
    """Sample large files. This is a ranking proxy for the OCI zstd sizes."""
    if size < MIB:
        return size
    offsets = (0, (size - SAMPLE_BYTES) // 2, size - SAMPLE_BYTES)
    with path.open("rb") as stream:
        samples = []
        for offset in offsets:
            stream.seek(offset)
            samples.append(stream.read(SAMPLE_BYTES))
    compressed = sum(len(zlib.compress(sample, 1)) for sample in samples)
    return min(size, max(1, size * compressed // (len(samples) * SAMPLE_BYTES)))


def regular_files(path):
    paths = path.rglob("*") if path.is_dir() else [path]
    for file in paths:
        if not file.is_symlink() and file.is_file():
            yield file, file.stat()


def estimate_tree(path):
    return sum(estimated_bytes(file, stat.st_size) for file, stat in regular_files(path))


def partition(root, output, companion_bytes=0):
    groups = [output / str(index) for index in range(3)]
    for group in groups:
        group.mkdir(parents=True, exist_ok=True)
    hardlinks = defaultdict(list)
    units = []
    for file, stat in regular_files(root):
        if stat.st_nlink > 1:
            hardlinks[stat.st_dev, stat.st_ino].append((file, stat.st_size))
        else:
            units.append([(file, stat.st_size)])
    units.extend(hardlinks.values())

    # Slot 0 is the residual venv. Slot 3 shares its layer with the other apps.
    sizes = [0, 0, 0, companion_bytes]
    candidates = []
    for unit in units:
        paths = sorted(file for file, _ in unit)
        size = unit[0][1]
        estimate = estimated_bytes(paths[0], size)
        if size < MOVABLE_BYTES:
            sizes[0] += estimate
        else:
            candidates.append((estimate, paths))
    for estimate, files in sorted(candidates, key=lambda item: (-item[0], item[1][0].relative_to(root).as_posix())):
        index = sizes.index(min(sizes))
        sizes[index] += estimate
        if index == 0:
            continue
        group = groups[index - 1]
        for file in files:
            relative = file.relative_to(root)
            destination = group / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            for directory in relative.parents:
                if directory.parts:
                    shutil.copystat(root / directory, group / directory)
            file.rename(destination)
    print("Estimated wire bytes across four runtime payloads:", sizes)
    return sizes


if __name__ == "__main__":
    companions = (Path("/opt/ComfyUI"), 
                  Path("/tmp/notebook-payload"), Path("/tmp/caddy-payload"), Path("/tmp/llama-payload"))
    partition(Path("/opt/venv"), Path("/runtime-parts"), sum(map(estimate_tree, companions)))
