"""Knowledge layer package (built-in parts DB + Datasheet PDF parser)."""

from circuitguard.knowledge.datasheet import extract_relevant_pdf_pages, parse_datasheet_to_spec
from circuitguard.knowledge.parts_db import BUILTIN_PARTS, PartSpec, lookup_builtin_part

__all__ = [
    "BUILTIN_PARTS",
    "PartSpec",
    "extract_relevant_pdf_pages",
    "lookup_builtin_part",
    "parse_datasheet_to_spec",
]
