import io
import uuid

import segno


def field_url(base_url: str, token: uuid.UUID) -> str:
    return f"{base_url.rstrip('/')}/t/{token}"


def svg(url: str) -> bytes:
    # Built in memory on every request, nothing is written to disk.
    buffer = io.BytesIO()
    segno.make(url, error="m").save(buffer, kind="svg", scale=8, light="white")
    return buffer.getvalue()


def data_uri(url: str) -> str:
    return segno.make(url, error="m").svg_data_uri(scale=5, light="white")
