"""S3-compatible persistent object storage helpers (AWS S3, R2, Backblaze)."""
from __future__ import annotations

import os
from functools import lru_cache


@lru_cache(maxsize=1)
def _client():
    import boto3

    endpoint = os.environ.get("S3_ENDPOINT_URL") or None
    region = os.environ.get("S3_REGION", "auto")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=os.environ.get("S3_ACCESS_KEY_ID"),
        aws_secret_access_key=os.environ.get("S3_SECRET_ACCESS_KEY"),
    )


def configured() -> bool:
    return bool(os.environ.get("S3_BUCKET"))


def upload(key: str, content: bytes, content_type: str = "application/octet-stream") -> None:
    bucket = os.environ.get("S3_BUCKET")
    if not bucket:
        raise RuntimeError("S3_BUCKET must be configured for persistent uploads")
    _client().put_object(Bucket=bucket, Key=key, Body=content, ContentType=content_type)


def download(key: str) -> bytes:
    bucket = os.environ.get("S3_BUCKET")
    if not bucket:
        raise RuntimeError("S3_BUCKET must be configured for persistent uploads")
    return _client().get_object(Bucket=bucket, Key=key)["Body"].read()


def delete(key: str) -> None:
    bucket = os.environ.get("S3_BUCKET")
    if bucket:
        _client().delete_object(Bucket=bucket, Key=key)
