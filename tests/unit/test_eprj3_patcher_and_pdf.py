"""Unit tests for native .eprj3/.esch2 patcher and PDF datasheet parser."""

from pathlib import Path
from unittest.mock import MagicMock

import pymupdf

from circuitguard.fix.eprj3_patcher import _patch_esch2_component_attrs
from circuitguard.knowledge.datasheet import extract_relevant_pdf_pages, parse_datasheet_to_spec
from circuitguard.llm.adapter import LlmResponse


def test_patch_esch2_component_attrs_preserves_format(tmp_path: Path):
    esch2 = tmp_path / "P1.esch2"
    esch2.write_text(
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"p1"}|\n'
        '{"type":"COMPONENT","ticket":2,"id":"comp1"}||{"x":100,"y":100}|\n'
        '{"type":"ATTR","ticket":3,"id":"a1"}||{"parentId":"comp1","key":"Value","value":"35k"}|\n'
        '{"type":"ATTR","ticket":4,"id":"a2"}||{"parentId":"comp1","key":"Designator","value":"R1"}|\n',
        encoding="utf-8",
    )
    ok = _patch_esch2_component_attrs(esch2, "comp1", {"Value": "30.9k"})
    assert ok is True
    content = esch2.read_text(encoding="utf-8")
    assert '"value":"30.9k"' in content
    assert '"value":"R1"' in content


def test_pdf_datasheet_extract_and_cache(tmp_path: Path):
    pdf_path = tmp_path / "MP1584EN.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "MP1584EN Datasheet\nAbsolute Maximum Ratings: VIN = 28V\n"
        "Electrical Characteristics: Feedback Reference Voltage VFB = 0.8V\n"
        "Pin Description: EN pin must be pulled high to enable.",
    )
    doc.save(str(pdf_path))
    doc.close()

    pages = extract_relevant_pdf_pages(pdf_path)
    assert len(pages) == 1
    assert pages[0][0] == 1

    fake_adapter = MagicMock()
    fake_adapter.chat_json.return_value = LlmResponse(
        ok=True,
        parsed_json={
            "category": "buck",
            "v_in_min": 4.5,
            "v_in_max": 28.0,
            "v_fb": 0.8,
            "five_v_tolerant": False,
            "required_pull_pins": ["EN"],
            "vdd_pins": ["VIN"],
            "gnd_pins": ["GND"],
            "notes": "[p.1] VIN_max=28V, VFB=0.8V",
        },
    )
    cache_dir = tmp_path / "cache"
    spec = parse_datasheet_to_spec("MP1584EN", pdf_path, adapter=fake_adapter, cache_dir=cache_dir)
    assert spec is not None
    assert spec.v_fb == 0.8
    assert spec.v_in_max == 28.0
    # Second call hits local JSON cache without invoking LLM again
    fake_adapter.chat_json.reset_mock()
    spec2 = parse_datasheet_to_spec("MP1584EN", pdf_path, adapter=fake_adapter, cache_dir=cache_dir)
    assert spec2 is not None and spec2.v_fb == 0.8
    fake_adapter.chat_json.assert_not_called()
