"""LLM cross-component semantic schematic reviewer with evidence enforcement."""

from __future__ import annotations

import json
from typing import Any, Optional

from circuitguard.graph.model import DesignGraph
from circuitguard.knowledge.parts_db import PartSpec, lookup_builtin_part
from circuitguard.llm.adapter import LlmResponse, ModelAdapter
from circuitguard.review.finding import Evidence, Finding, Location, Severity

REVIEW_SYSTEM_PROMPT = """你是资深硬件审图专家。你将收到一个嘉立创EDA原理图的精简语义图（器件、引脚、网络与推断电压）以及已经检出的确定性规则问题。
请重点排查确定性规则**未覆盖**的跨器件语义错误（例如：CH340 V3引脚在5V/3.3V下接法错误、TX/RX直连未交叉、芯片引脚功能接错、缺少关键外围电路等）。

严格要求：
1. 绝对不要重复 `already_found` 中已检出器件/网络的同类问题。
2. 只报告会导致电路**无法工作或烧毁器件**的明确电气错误；对于可选增强项（如“建议加TVS/ESD/保险丝”），不要误报为错误，如无明确新故障请直接返回空数组 []。
3. 只输出严格 JSON 数组，每项格式：
[
  {
    "title": "简短问题标题",
    "severity": "致命|错误|警告|建议",
    "designator": "器件位号，如 U3",
    "pin": "引脚名或编号，可为空",
    "net": "网络名，可为空",
    "message": "清晰说明问题原因与后果",
    "quote": "依据的技术规范或手册依据（必填，否则降级）",
    "confidence": 0.0到1.0
  }
]
3. 如果没有发现新的明确问题，直接返回空数组 []。禁止臆测。"""


def build_compact_context(
    graph: DesignGraph,
    existing_findings: list[Finding],
    extra_specs: Optional[dict[str, PartSpec]] = None,
) -> str:
    """Serialize DesignGraph into a token-efficient JSON summary for LLM review."""
    specs_used: dict[str, str] = {}
    comps_summary: list[dict[str, Any]] = []
    for c in graph.components:
        spec = (extra_specs or {}).get((c.mpn or c.name or "").upper()) or lookup_builtin_part(
            c.mpn, c.name, c.value
        )
        if spec and spec.notes:
            specs_used[c.mpn or c.name] = spec.notes
        comps_summary.append(
            {
                "des": c.designator,
                "mpn": c.mpn or c.name,
                "val": c.value,
                "pins": [
                    {"n": p.number, "name": p.name, "net": p.net}
                    for p in c.pins
                ],
            }
        )
    nets_summary = {
        name: {"v": net.voltage, "gnd": net.is_ground, "pwr": net.is_power}
        for name, net in graph.nets.items()
    }
    already = [
        {"rule": f.rule_id, "des": f.location.designator, "net": f.location.net, "title": f.title}
        for f in existing_findings
    ]
    payload = {
        "project": graph.project_name,
        "components": comps_summary,
        "nets": nets_summary,
        "known_specs": specs_used,
        "already_found": already,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def run_llm_semantic_review(
    graph: DesignGraph,
    existing_findings: list[Finding],
    adapter: Optional[ModelAdapter],
    extra_specs: Optional[dict[str, PartSpec]] = None,
) -> tuple[list[Finding], Optional[LlmResponse]]:
    """Run LLM semantic review; degrades gracefully to [] if adapter is unavailable or fails."""
    if adapter is None:
        return [], None

    ctx = build_compact_context(graph, existing_findings, extra_specs)
    resp = adapter.chat_json(
        system_prompt=REVIEW_SYSTEM_PROMPT,
        user_prompt=f"请审查以下原理图语义数据：\n{ctx}",
    )
    if not resp.ok or not isinstance(resp.parsed_json, list):
        return [], resp

    sev_map = {
        "致命": Severity.CRITICAL,
        "错误": Severity.ERROR,
        "警告": Severity.WARNING,
        "建议": Severity.INFO,
    }
    # Deduplicate against deterministic findings on the same designator/net
    existing_keys = {
        (f.location.designator.upper(), f.location.net.upper())
        for f in existing_findings
        if f.location.designator or f.location.net
    }
    existing_des = {f.location.designator.upper() for f in existing_findings if f.location.designator}

    findings: list[Finding] = []
    for idx, item in enumerate(resp.parsed_json, start=1):
        if not isinstance(item, dict):
            continue
        des = str(item.get("designator") or "").strip()
        net = str(item.get("net") or "").strip()
        if (des.upper(), net.upper()) in existing_keys or (des and des.upper() in existing_des and not net):
            continue
        quote = str(item.get("quote") or "").strip()
        raw_sev = sev_map.get(str(item.get("severity") or "建议"), Severity.INFO)
        conf = float(item.get("confidence") or 0.7)
        # Evidence enforcement: findings without quote are downgraded to INFO & capped confidence
        if not quote:
            raw_sev = Severity.INFO
            conf = min(conf, 0.5)
        findings.append(
            Finding(
                id=f"LLM-{idx:03d}",
                rule_id="LLM",
                title=str(item.get("title") or "LLM 语义审查发现"),
                severity=raw_sev,
                location=Location(
                    designator=str(item.get("designator") or ""),
                    pin=str(item.get("pin") or ""),
                    net=str(item.get("net") or ""),
                ),
                message=str(item.get("message") or ""),
                evidence=Evidence(
                    source="llm",
                    quote=quote or "未提供明确手册引用（已自动降级为建议复核）",
                ),
                confidence=max(0.0, min(1.0, conf)),
            )
        )
    return findings, resp
