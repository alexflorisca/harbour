"""Blob storage for uploaded files: the local filesystem or any S3-compatible bucket."""

import shutil
from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO, Iterator

from . import tenant
from .config import get_settings


class Storage(ABC):
    name: str

    @abstractmethod
    def put(self, key: str, data: BinaryIO, mime: str) -> None: ...

    @abstractmethod
    def open(self, key: str) -> Iterator[bytes]: ...

    @abstractmethod
    def read(self, key: str) -> bytes: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    def local_path(self, key: str) -> Path | None:
        """Where the file is on disk, when it is on this machine's disk."""
        return None


class LocalStorage(Storage):
    name = "local"

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"invalid storage key: {key}")
        return path

    def put(self, key: str, data: BinaryIO, mime: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Renamed into place once whole, so a full disk leaves no cut-off file under the key.
        partial = path.with_name(path.name + ".partial")
        try:
            with open(partial, "wb") as f:
                shutil.copyfileobj(data, f)
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)

    def open(self, key: str) -> Iterator[bytes]:
        with open(self._path(key), "rb") as f:
            while chunk := f.read(1024 * 256):
                yield chunk

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def local_path(self, key: str) -> Path | None:
        return self._path(key)


class StorageUnavailable(OSError):
    """The storage service refused or failed a request: throttled, down, or misconfigured."""


class S3Storage(Storage):
    name = "s3"

    def __init__(self, bucket: str, prefix: str, endpoint_url: str | None, region: str | None):
        import boto3

        self.bucket = bucket
        self.prefix = prefix
        self.client = boto3.client("s3", endpoint_url=endpoint_url, region_name=region)

    def put(self, key: str, data: BinaryIO, mime: str) -> None:
        try:
            self.client.upload_fileobj(data, self.bucket, self.prefix + key, ExtraArgs={"ContentType": mime})
        except Exception as e:
            # As an OSError, like a local disk failure, so callers handle "storage is down" the same either way.
            raise OSError(f"couldn't store {key}: {e}") from e

    def open(self, key: str) -> Iterator[bytes]:
        try:
            body = self.client.get_object(Bucket=self.bucket, Key=self.prefix + key)["Body"]
        except self.client.exceptions.NoSuchKey as e:
            raise FileNotFoundError(key) from e
        except Exception as e:
            raise StorageUnavailable(f"couldn't read {key}: {e}") from e
        yield from body.iter_chunks(1024 * 256)

    def read(self, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=self.prefix + key)["Body"].read()
        except self.client.exceptions.NoSuchKey as e:
            raise FileNotFoundError(key) from e
        except Exception as e:
            raise StorageUnavailable(f"couldn't read {key}: {e}") from e

    def delete(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=self.prefix + key)
        except Exception as e:
            raise StorageUnavailable(f"couldn't delete {key}: {e}") from e

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self.prefix + key)
            return True
        except self.client.exceptions.ClientError:
            return False


_storages: dict[tuple[str, str], Storage] = {}


def get_storage() -> Storage:
    """The current person's file store: their folder, or their prefix in the bucket."""
    s = get_settings()
    if s.storage_backend == "s3":
        if not s.s3_bucket:
            raise RuntimeError("HARBOUR_S3_BUCKET must be set when HARBOUR_STORAGE_BACKEND=s3")
        user = tenant.current()
        prefix = s.s3_prefix if user is None or user.owner else f"{s.s3_prefix}users/{user.id}/"
        key = ("s3", f"{s.s3_bucket}/{prefix}")
        if key not in _storages:
            _storages[key] = S3Storage(s.s3_bucket, prefix, s.s3_endpoint_url, s.s3_region)
    else:
        key = ("local", str(s.files_path))
        if key not in _storages:
            _storages[key] = LocalStorage(s.files_path)
    return _storages[key]
