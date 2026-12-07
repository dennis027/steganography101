"""CSV exports: streamed, row-capped and safe to open in spreadsheet software.

Cells that a spreadsheet would treat as a formula (leading = + - @, tab or CR) are prefixed
with an apostrophe (OWASP "CSV injection"), since filenames, titles and notes are user input.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from django.conf import settings
from django.http import StreamingHttpResponse
from django.utils import timezone

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(v: Any) -> str:
    if v is None:
        return ""
    if hasattr(v, "isoformat"):
        return str(v.isoformat())
    s = str(v)
    return "'" + s if s.startswith(_FORMULA_PREFIXES) else s


class _Echo:
    def write(self, value: str) -> str:
        return value


def max_rows() -> int:
    return int(getattr(settings, "UMBRA_EXPORT_MAX_ROWS", 50_000))


def csv_response(name: str, header: Sequence[str], rows: Iterable[Sequence[Any]],
                 total: int) -> StreamingHttpResponse:
    writer = csv.writer(_Echo())
    limit = max_rows()

    def stream() -> Iterator[str]:
        yield "﻿"  # BOM so spreadsheet software reads UTF-8
        yield writer.writerow(header)
        for i, row in enumerate(rows):
            if i >= limit:
                break
            yield writer.writerow([safe_cell(c) for c in row])

    stamp = timezone.now().strftime("%Y%m%d-%H%M%S")
    resp = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="umbra-{name}-{stamp}.csv"'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["X-Umbra-Rows"] = str(min(total, limit))
    resp["X-Umbra-Truncated"] = "true" if total > limit else "false"
    resp["Access-Control-Expose-Headers"] = "X-Umbra-Rows, X-Umbra-Truncated"
    return resp
