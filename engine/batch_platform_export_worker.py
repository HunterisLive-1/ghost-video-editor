"""Phase 13.2 — batch jobs are run via :class:`TimelineMergeExportWorker` in series.

This module exists as a stable import point; see :mod:`engine.batch_platform_export`.
"""

from __future__ import annotations

from engine.batch_platform_export import (
    BATCH_PLATFORM_TARGETS,
    BatchPlatformTarget,
    build_timeline_merge_batch_jobs,
)

__all__ = [
    "BATCH_PLATFORM_TARGETS",
    "BatchPlatformTarget",
    "build_timeline_merge_batch_jobs",
]
