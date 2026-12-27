"""Transactional fix executor package."""

from circuitguard.fix.executor import (
    FixReport,
    PatchOutcome,
    apply_patches_live,
    apply_patches_offline,
    collect_fixable_findings,
)

__all__ = [
    "FixReport",
    "PatchOutcome",
    "apply_patches_live",
    "apply_patches_offline",
    "collect_fixable_findings",
]
