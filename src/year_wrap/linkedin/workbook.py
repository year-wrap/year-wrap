"""Read-only loading of an XLSX file into plain grids of cell values."""

import os
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from year_wrap.errors import InputError

MAX_COLUMNS = 64
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_ROWS = 20_000
MAX_SHEETS = 32
MAX_UNPACKED_BYTES = 200 * 1024 * 1024

type Row = tuple[object, ...]


@dataclass(frozen=True)
class Sheet:
    """One worksheet. Row ``i`` of ``rows`` is spreadsheet row ``i + 1``."""

    rows: tuple[Row, ...]
    title: str


def load(path: Path) -> tuple[Sheet, ...]:
    """Load every worksheet of the workbook at ``path``.

    The file is opened for reading only. Formulas are not evaluated (cached
    values are read), and macros and external links are not loaded.
    """
    try:
        size = os.stat(path).st_size
    except OSError:
        raise InputError("export file not found or not readable") from None
    if size > MAX_FILE_BYTES:
        raise InputError("export file is larger than the 20 MB limit")

    try:
        with open(path, "rb") as stream:
            _check_archive(stream)
            stream.seek(0)
            return _read(stream)
    except InputError:
        raise
    except OSError:
        raise InputError("export file not found or not readable") from None
    except Exception:
        # Whatever the XLSX library raised may quote the file, so it is dropped.
        raise InputError("export file is not a readable XLSX workbook") from None


def _check_archive(stream: IO[bytes]) -> None:
    if not zipfile.is_zipfile(stream):
        raise InputError("export file is not a readable XLSX workbook")
    with zipfile.ZipFile(stream) as archive:
        if sum(info.file_size for info in archive.infolist()) > MAX_UNPACKED_BYTES:
            raise InputError("export file unpacks to more than the 200 MB limit")


def _read(stream: IO[bytes]) -> tuple[Sheet, ...]:
    # Imported here so that start-up settings in the CLI apply first.
    from openpyxl import load_workbook

    book = load_workbook(
        stream,
        data_only=True,
        keep_links=False,
        keep_vba=False,
        read_only=True,
    )
    try:
        sheets = []
        for worksheet in book.worksheets[:MAX_SHEETS]:
            rows: list[Row] = []
            for index, row in enumerate(worksheet.iter_rows(values_only=True)):
                if index >= MAX_ROWS:
                    raise InputError("export has a sheet with more than 20000 rows")
                rows.append(_trim(tuple(row[:MAX_COLUMNS])))
            while rows and not rows[-1]:
                rows.pop()
            sheets.append(Sheet(rows=tuple(rows), title=str(worksheet.title)))
        return tuple(sheets)
    finally:
        book.close()


def _trim(row: Row) -> Row:
    cells = [None if isinstance(cell, str) and not cell.strip() else cell for cell in row]
    while cells and cells[-1] is None:
        cells.pop()
    return tuple(cells)
