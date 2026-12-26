# -*- coding: utf-8 -*-
"""ZipMate 核心包。"""

from .archive import (
    ArchiveError,
    FORMAT_SUFFIXES,
    compress,
    detect_format,
    extract_archive,
    is_archive,
)
from .splitter import SplitError, collect_volumes, merge_volumes, split_file
from .external import ExternalToolError, tool_status

__all__ = [
    "ArchiveError",
    "FORMAT_SUFFIXES",
    "compress",
    "detect_format",
    "extract_archive",
    "is_archive",
    "SplitError",
    "collect_volumes",
    "merge_volumes",
    "split_file",
    "ExternalToolError",
    "tool_status",
]
