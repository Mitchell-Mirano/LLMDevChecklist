"""Minimal adapter descriptor for language/framework-specific rules."""

from dataclasses import dataclass, field
from typing import Tuple


@dataclass(frozen=True)
class FrameworkAdapter:
    """Metadata describing a supported framework or language ecosystem."""

    name: str
    extensions: Tuple[str, ...]
    entry_point_patterns: Tuple[str, ...] = field(default_factory=tuple)
    style_extensions: Tuple[str, ...] = field(default_factory=tuple)
