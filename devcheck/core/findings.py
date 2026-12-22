"""Unified diagnostic finding model shared across all frameworks and auditors."""

from dataclasses import asdict, dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class Finding:
    """Normalized representation of a single audit finding."""

    file: str
    line_no: int
    rule: str
    matched: str
    message: str
    severity: str = "warning"
    category: str = "general"
    framework: str = "common"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
