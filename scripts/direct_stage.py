"""Durable byte cursors for independent ranges of one staged model."""
import asyncio
import os

CHECKPOINT_BYTES = 512 * 1024**2


async def finish_disk_operation(function, *args):
    """Keep the destination lock until a submitted disk operation finishes."""
    operation = asyncio.create_task(asyncio.to_thread(function, *args))
    try:
        return await asyncio.shield(operation)
    except asyncio.CancelledError:
        await operation
        raise


def sync_directory(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def prepare(path, size):
    if path.exists():
        if path.stat().st_size != size:
            raise ValueError("Direct-stage file size differs from its locked identity")
        return
    if any(path.parent.glob("range-*.cursor")):
        raise ValueError("Direct-stage data is missing while resume cursors exist")
    with path.open("xb") as file:
        file.truncate(size)
        os.fsync(file.fileno())
    sync_directory(path.parent)


def read_cursor(checkpoint, length):
    if not checkpoint.exists():
        return 0
    value = checkpoint.read_text(encoding="ascii").strip()
    if not value.isdecimal() or len(value) > 20 or int(value) > length:
        raise ValueError("Invalid direct-stage resume cursor")
    return int(value)


def checkpoint_range(path, checkpoint, received):
    # Persist the payload before making a new cursor visible to a restart.
    with path.open("r+b", buffering=0) as file:
        sync_data = getattr(os, "fdatasync", os.fsync)
        sync_data(file.fileno())
    temporary = checkpoint.with_suffix(".tmp")
    with temporary.open("w", encoding="ascii") as file:
        file.write(str(received))
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary, checkpoint)
    sync_directory(checkpoint.parent)


def write_at(file, offset, data):
    remaining = memoryview(data)
    positional_write = getattr(os, "pwrite", None)
    if positional_write is None:
        # Each range owns its own file descriptor in the Windows fixtures.
        file.seek(offset)
    while remaining:
        written = (positional_write(file.fileno(), remaining, offset)
                   if positional_write else file.write(remaining))
        if not written:
            raise OSError("Short direct-stage write")
        offset += written
        remaining = remaining[written:]
