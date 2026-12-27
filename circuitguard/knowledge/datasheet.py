"""Datasheet PDF parser with structured parameter extraction and local caching."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

import pymupdf as fitz  # PyMuPDF

from circuitguard.knowledge.parts_db import PartSpec
from circuitguard.llm.adapter import ModelAdapter

CACHE_DIR = Path(__file__).parent / "cache"

KEY_KEYWORDS = (
    "absolute maximum",
    "recommended operating",
    "electrical characteristics",
    "pin configuration",
    "pin description",
    "feedback",
    "typical application",
    "绝对最大额定",
    "推荐工作条件",
    "引脚定义",
)

EXTRACT_SYSTEM_PROMPT = """你是资深硬件工程师。请从给定的芯片数据手册（Datasheet）片段中提取关键电气参数，仅输出严格 JSON，不要输出任何额外说明。
JSON Schema:
{
  "category": "ldo|buck|charger|mcu|usb_uart|usb_c|sensor|other",
  "v_in_min": number | null,
  "v_in_max": number | null,
  "v_out_fixed": number | null,
  "v_fb": number | null,
  "v_dropout": number | null,
  "v_io_max": number | null,
  "five_v_tolerant": boolean,
  "required_pull_pins": string[],
  "vdd_pins": string[],
  "gnd_pins": string[],
  "notes": "简短总结关键注意事项，必须注明页码，如 [p.3] ..."
}
如果手册片段中未提及某字段，请填 null，禁止编造。"""


def extract_relevant_pdf_pages(pdf_path: Path, max_pages: int = 8) -> list[tuple[int, str]]:
    """Extract text from the most electrically relevant pages of a datasheet PDF."""
    doc = fitz.open(str(pdf_path))
    scored: list[tuple[int, int, str]] = []
    try:
        for idx in range(len(doc)):
            text = doc[idx].get_text("text") or ""
            low = text.lower()
            score = sum(2 for kw in KEY_KEYWORDS if kw in low)
            if idx < 3:
                score += 1  # cover/overview pages often contain key specs
            if score > 0 and text.strip():
                scored.append((score, idx + 1, text[:3000]))
    finally:
        doc.close()

    scored.sort(key=lambda x: (-x[0], x[1]))
    top = scored[:max_pages]
    top.sort(key=lambda x: x[1])
    return [(page_no, txt) for _, page_no, txt in top]


def _safe_cache_key(mpn: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", mpn.strip().upper())


def parse_datasheet_to_spec(
    mpn: str,
    pdf_path: Path,
    adapter: Optional[ModelAdapter] = None,
    cache_dir: Path = CACHE_DIR,
) -> Optional[PartSpec]:
    """Extract PartSpec from a Datasheet PDF (uses cache first; requires LLM if uncached)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{_safe_cache_key(mpn)}.json"
    if cache_file.exists():
        try:
            return PartSpec.model_validate_json(cache_file.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass

    if not pdf_path.exists() or adapter is None:
        return None

    pages = extract_relevant_pdf_pages(pdf_path)
    if not pages:
        return None

    context = "\n\n".join(f"--- [Page {pno}] ---\n{txt}" for pno, txt in pages)
    resp = adapter.chat_json(
        system_prompt=EXTRACT_SYSTEM_PROMPT,
        user_prompt=f"芯片型号: {mpn}\n\n手册片段:\n{context}",
    )
    if not resp.ok or not isinstance(resp.parsed_json, dict):
        return None

    data = dict(resp.parsed_json)
    data["mpn_patterns"] = [mpn]
    data["source"] = f"datasheet:{pdf_path.name}"
    try:
        spec = PartSpec.model_validate(data)
        cache_file.write_text(spec.model_dump_json(indent=2), encoding="utf-8")
        return spec
    except Exception:  # noqa: BLE001
        return None
