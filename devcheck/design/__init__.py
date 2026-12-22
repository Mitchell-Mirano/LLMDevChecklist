"""Scalable, multi-project Design System & Accessibility Auditor."""

from .auditor import check_design
from .contrast import contrast_ratio, evaluate_contrast, parse_color
from .inventory import build_design_inventory, format_inventory_markdown, format_inventory_text

__all__ = [
    "check_design",
    "contrast_ratio",
    "evaluate_contrast",
    "parse_color",
    "build_design_inventory",
    "format_inventory_text",
    "format_inventory_markdown",
]
