"""Deterministic electrical safety & schematic design rules (R01–R14)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import yaml

from circuitguard.graph.model import (
    Component,
    DesignGraph,
    E24_BASE,
    E96_BASE,
    Pin,
    format_resistance,
    nearest_standard_value,
    parse_capacitance,
    parse_package_power,
    parse_resistance,
    parse_voltage_rating,
)
from circuitguard.knowledge.parts_db import PartSpec, lookup_builtin_part
from circuitguard.review.finding import Evidence, Finding, Location, PatchOp, Severity


class RuleEngine:
    """Runs 16 deterministic electrical rules (R01–R16) against a DesignGraph."""

    DEFAULT_THRESHOLDS: dict[str, float] = {
        "cap_derating_ceramic": 1.5,
        "cap_derating_tantalum": 2.0,
        "resistor_power_derating": 0.5,
        "feedback_tolerance_pct": 3.0,
        "i2c_pullup_min_ohm": 1000.0,
        "i2c_pullup_max_ohm": 20000.0,
        "crystal_cl_tolerance_pct": 25.0,
    }

    def __init__(
        self,
        extra_specs: Optional[dict[str, PartSpec]] = None,
        rules_config_path: Optional[str | Path] = None,
    ) -> None:
        self.extra_specs = extra_specs or {}
        self._counter = 0
        self.thresholds: dict[str, float] = dict(self.DEFAULT_THRESHOLDS)
        self.disabled_rules: set[str] = set()
        self._load_rules_config(rules_config_path)

    def _load_rules_config(self, config_path: Optional[str | Path]) -> None:
        p = Path(config_path) if config_path else Path("custom_rules.yaml")
        if not p.exists():
            return
        try:
            data: dict[str, Any] = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            for k, v in (data.get("thresholds") or {}).items():
                if k in self.thresholds:
                    self.thresholds[k] = float(v)
            self.disabled_rules = {str(r).upper() for r in (data.get("disabled_rules") or [])}
        except Exception:  # noqa: BLE001
            pass

    def _next_id(self, rule_id: str) -> str:
        self._counter += 1
        return f"{rule_id}-{self._counter:03d}"

    def _spec(self, comp: Component) -> Optional[PartSpec]:
        key = (comp.mpn or comp.name or "").upper()
        if key in self.extra_specs:
            return self.extra_specs[key]
        return lookup_builtin_part(comp.mpn, comp.name, comp.value)

    def run_all(self, graph: DesignGraph) -> list[Finding]:
        self._counter = 0
        findings: list[Finding] = []
        findings.extend(self.r01_capacitor_derating(graph))
        findings.extend(self.r02_resistor_power(graph))
        findings.extend(self.r03_feedback_divider(graph))
        findings.extend(self.r04_regulator_vin_dropout(graph))
        findings.extend(self.r05_r06_i2c_pullup(graph))
        findings.extend(self.r07_voltage_domain_conflict(graph))
        findings.extend(self.r08_floating_control_pins(graph))
        findings.extend(self.r09_usbc_cc_pulldown(graph))
        findings.extend(self.r10_vdd_decoupling(graph))
        findings.extend(self.r11_led_current_limit(graph))
        findings.extend(self.r12_unconnected_power_pins(graph))
        findings.extend(self.r13_charger_prog_resistor(graph))
        findings.extend(self.r14_crystal_load_caps(graph))
        findings.extend(self.r15_ch340_v3_pin(graph))
        findings.extend(self.r16_duplicate_designators(graph))
        findings.extend(self.r17_uart_tx_rx_crossover(graph))
        findings.extend(self.r18_regulator_output_bulk_cap(graph))
        findings.extend(self.r19_single_pin_named_signal_net(graph))
        findings.extend(self.r20_power_rail_short_zero_ohm(graph))
        findings.extend(self.r21_ldo_thermal_dissipation(graph))
        if self.disabled_rules:
            findings = [f for f in findings if f.rule_id.upper() not in self.disabled_rules]
        return findings

    # ---- R01: Capacitor Voltage Derating ----
    def r01_capacitor_derating(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            if comp.prefix != "C" or len(comp.pins) < 2:
                continue
            v1 = graph.net_voltage(comp.pins[0].net)
            v2 = graph.net_voltage(comp.pins[1].net)
            if v1 is None or v2 is None:
                continue
            v_applied = abs(v1 - v2)
            if v_applied <= 0.1:
                continue
            rating_text = " ".join(
                str(x)
                for x in (
                    comp.value,
                    comp.name,
                    comp.properties.get("Voltage", ""),
                    comp.properties.get("Rated Voltage", ""),
                    comp.properties.get("耐压", ""),
                )
            )
            v_rated = parse_voltage_rating(rating_text)
            if v_rated is None:
                continue
            is_tantalum = "TANT" in rating_text.upper() or "钽" in rating_text
            factor = self.thresholds["cap_derating_tantalum"] if is_tantalum else self.thresholds["cap_derating_ceramic"]
            v_req = round(v_applied * factor, 2)
            if v_rated < v_req:
                # Suggest next standard voltage rating
                std_v = next((v for v in (6.3, 10, 16, 25, 35, 50, 63, 100) if v >= v_req), 100)
                cap_part = comp.value.split()[0] if comp.value else "10uF"
                new_val = f"{cap_part} {std_v}V"
                out.append(
                    Finding(
                        id=self._next_id("R01"),
                        rule_id="R01",
                        title="电容耐压降额不足",
                        severity=Severity.CRITICAL if v_rated < v_applied else Severity.ERROR,
                        location=Location(
                            designator=comp.designator,
                            net=comp.pins[0].net or "",
                            schematic_name=comp.schematic_name,
                            page_name=comp.page_name,
                            primitive_id=comp.primitive_id,
                        ),
                        message=(
                            f"电容 {comp.designator} 施加电压约 {v_applied:.2f}V，标称耐压 {v_rated:g}V，"
                            f"低于 {factor:g}x 降额要求（需 ≥ {v_req:.2f}V）。"
                        ),
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"|{v1:g}V - {v2:g}V| = {v_applied:.2f}V; {v_applied:.2f}V × {factor:g} = {v_req:.2f}V > {v_rated:g}V",
                        ),
                        fix=PatchOp(
                            action="update_value",
                            summary=f"将 {comp.designator} 耐压升级至 {std_v}V ({new_val})",
                            target={"designator": comp.designator, "primitiveId": comp.primitive_id},
                            payload={"properties": {"Value": new_val, "Voltage": f"{std_v}V"}},
                        ),
                    )
                )
        return out

    # ---- R02: Resistor Power Dissipation ----
    def r02_resistor_power(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            if comp.prefix != "R" or len(comp.pins) < 2:
                continue
            ohms = parse_resistance(comp.value)
            if not ohms or ohms <= 0:
                continue
            v1 = graph.net_voltage(comp.pins[0].net)
            v2 = graph.net_voltage(comp.pins[1].net)
            if v1 is None or v2 is None:
                continue
            dv = abs(v1 - v2)
            if dv <= 0.1:
                continue
            power = (dv * dv) / ohms
            rated = parse_package_power(comp.footprint, comp.properties)
            limit = rated * self.thresholds["resistor_power_derating"]
            if power > limit:
                r_min = nearest_standard_value((dv * dv) / limit, E24_BASE)
                r_str = format_resistance(r_min)
                out.append(
                    Finding(
                        id=self._next_id("R02"),
                        rule_id="R02",
                        title="电阻功耗超过降额上限",
                        severity=Severity.CRITICAL if power > rated else Severity.ERROR,
                        location=Location(
                            designator=comp.designator,
                            net=comp.pins[0].net or "",
                            schematic_name=comp.schematic_name,
                            page_name=comp.page_name,
                            primitive_id=comp.primitive_id,
                        ),
                        message=(
                            f"电阻 {comp.designator} ({comp.value}) 两端压差 {dv:.2f}V，功耗 {power*1000:.1f}mW，"
                            f"超过封装额定 {rated*1000:.0f}mW 的 50% 降额上限（{limit*1000:.1f}mW）。"
                        ),
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"P = {dv:.2f}² / {ohms:g} = {power:.4f}W > 0.5 × {rated:g}W; 安全最小阻值 ≥ {r_str}",
                        ),
                        fix=PatchOp(
                            action="update_value",
                            summary=f"将 {comp.designator} 阻值调整至安全功耗区间 {r_str}（或升级封装功率）",
                            target={"designator": comp.designator, "primitiveId": comp.primitive_id},
                            payload={"properties": {"Value": r_str}},
                        ),
                    )
                )
        return out

    # ---- R03: DC-DC / LDO Feedback Divider ----
    def r03_feedback_divider(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            spec = self._spec(comp)
            if not spec or not spec.v_fb:
                continue
            fb_pins = comp.pin_by_name("FB", "ADJ", "VFB")
            if not fb_pins or not fb_pins[0].net:
                continue
            fb_net = fb_pins[0].net
            # Find resistors connected to FB net
            r_top: Optional[tuple[Component, float, str, float]] = None
            r_bot: Optional[tuple[Component, float]] = None
            for other, _ in graph.components_on_net(fb_net):
                if other.prefix != "R" or len(other.pins) < 2:
                    continue
                ohms = parse_resistance(other.value)
                if not ohms:
                    continue
                other_net = other.pins[1].net if other.pins[0].net == fb_net else other.pins[0].net
                if not other_net:
                    continue
                net_obj = graph.nets.get(other_net)
                if net_obj and net_obj.is_ground:
                    r_bot = (other, ohms)
                elif net_obj and net_obj.voltage and net_obj.voltage > spec.v_fb:
                    r_top = (other, ohms, other_net, net_obj.voltage)

            if not (r_top and r_bot):
                continue
            r1_comp, r1_ohm, out_net, v_target = r_top
            _, r2_ohm = r_bot
            v_calc = spec.v_fb * (1.0 + r1_ohm / r2_ohm)
            err_pct = abs(v_calc - v_target) / v_target * 100.0
            if err_pct > self.thresholds["feedback_tolerance_pct"]:
                r1_ideal = r2_ohm * (v_target / spec.v_fb - 1.0)
                r1_std = nearest_standard_value(r1_ideal, E96_BASE)
                r1_str = format_resistance(r1_std)
                v_fixed = spec.v_fb * (1.0 + r1_std / r2_ohm)
                out.append(
                    Finding(
                        id=self._next_id("R03"),
                        rule_id="R03",
                        title="稳压器反馈分压输出电压错误",
                        severity=Severity.CRITICAL,
                        location=Location(
                            designator=r1_comp.designator,
                            pin="FB",
                            net=out_net,
                            schematic_name=r1_comp.schematic_name,
                            page_name=r1_comp.page_name,
                            primitive_id=r1_comp.primitive_id,
                        ),
                        message=(
                            f"{comp.designator} ({comp.mpn}) 目标输出 {out_net}={v_target:g}V，但当前分压 "
                            f"R1={r1_comp.designator}({r1_comp.value}), R2={r_bot[0].designator}({r_bot[0].value}) "
                            f"计算输出为 {v_calc:.3f}V（偏差 {err_pct:.1f}% > 3%）。"
                        ),
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=(
                                f"Vout = {spec.v_fb} × (1 + {r1_ohm:g}/{r2_ohm:g}) = {v_calc:.3f}V "
                                f"(目标 {v_target:g}V); 建议 R1={r1_str} → {v_fixed:.3f}V"
                            ),
                        ),
                        fix=PatchOp(
                            action="update_value",
                            summary=f"将反馈上电阻 {r1_comp.designator} 从 {r1_comp.value} 修正为 {r1_str}（输出 {v_fixed:.3f}V）",
                            target={"designator": r1_comp.designator, "primitiveId": r1_comp.primitive_id},
                            payload={"properties": {"Value": r1_str}},
                        ),
                    )
                )
        return out

    # ---- R04: Regulator Vin Max & LDO Dropout ----
    def r04_regulator_vin_dropout(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            spec = self._spec(comp)
            if not spec or spec.category not in ("ldo", "buck"):
                continue
            vin_pins = comp.pin_by_name("VIN", "IN", "VCC")
            if not vin_pins or not vin_pins[0].net:
                continue
            vin = graph.net_voltage(vin_pins[0].net)
            if vin is None:
                continue
            if spec.v_in_max is not None and vin > spec.v_in_max:
                out.append(
                    Finding(
                        id=self._next_id("R04"),
                        rule_id="R04",
                        title="稳压器输入电压超过绝对最大额定值",
                        severity=Severity.CRITICAL,
                        location=Location(
                            designator=comp.designator,
                            pin=vin_pins[0].name,
                            net=vin_pins[0].net,
                            schematic_name=comp.schematic_name,
                            page_name=comp.page_name,
                            primitive_id=comp.primitive_id,
                        ),
                        message=f"{comp.designator} 输入电压 {vin:g}V 超过上限 {spec.v_in_max:g}V。",
                        evidence=Evidence(
                            source=spec.source,
                            calculation=f"Vin={vin:g}V > Vin_max={spec.v_in_max:g}V",
                            quote=spec.notes,
                        ),
                    )
                )
            if spec.v_dropout is not None and spec.v_out_fixed is not None:
                if vin - spec.v_out_fixed < spec.v_dropout:
                    out.append(
                        Finding(
                            id=self._next_id("R04"),
                            rule_id="R04",
                            title="LDO 输入输出压差不足",
                            severity=Severity.ERROR,
                            location=Location(
                                designator=comp.designator,
                                pin=vin_pins[0].name,
                                net=vin_pins[0].net,
                                schematic_name=comp.schematic_name,
                                page_name=comp.page_name,
                                primitive_id=comp.primitive_id,
                            ),
                            message=(
                                f"{comp.designator} 输入 {vin:g}V、输出 {spec.v_out_fixed:g}V，"
                                f"压差 {vin - spec.v_out_fixed:.2f}V 小于最小压差 {spec.v_dropout:g}V。"
                            ),
                            evidence=Evidence(
                                source=spec.source,
                                calculation=f"Vin({vin:g}) - Vout({spec.v_out_fixed:g}) = {vin - spec.v_out_fixed:.2f}V < Vdropout({spec.v_dropout:g}V)",
                            ),
                        )
                    )
        return out

    # ---- R05 & R06: I2C Pull-Up Presence & Value ----
    def r05_r06_i2c_pullup(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        i2c_nets: set[str] = set()
        for net_name, net in graph.nets.items():
            u = net_name.upper()
            # Skip dual-mode I2C/SPI pins explicitly wired as SPI nets
            if any(k in u for k in ("MOSI", "MISO", "SCK", "SCLK", "SPI")):
                continue
            if any(k in u for k in ("SDA", "SCL", "I2C_DATA", "I2C_CLK")):
                i2c_nets.add(net_name)
                continue
            for _, _, pname in net.pins:
                pu = pname.upper()
                if any(k in pu for k in ("SDA", "SCL")):
                    i2c_nets.add(net_name)
                    break

        for net_name in sorted(i2c_nets):
            pullups: list[tuple[Component, float]] = []
            for comp, _ in graph.components_on_net(net_name):
                if comp.prefix != "R" or len(comp.pins) < 2:
                    continue
                other_net = comp.pins[1].net if comp.pins[0].net == net_name else comp.pins[0].net
                if other_net and graph.nets.get(other_net) and graph.nets[other_net].is_power and not graph.nets[other_net].is_ground:
                    ohms = parse_resistance(comp.value)
                    if ohms:
                        pullups.append((comp, ohms))
            if not pullups:
                out.append(
                    Finding(
                        id=self._next_id("R05"),
                        rule_id="R05",
                        title="I2C 总线缺少上拉电阻",
                        severity=Severity.ERROR,
                        location=Location(net=net_name),
                        message=f"I2C 网络 {net_name} 未检测到上拉至电源轨的电阻，开漏总线将无法输出高电平。",
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"网络 {net_name} 连接器件中无端接至电源轨的上拉电阻",
                        ),
                        fix=PatchOp(
                            action="add_component",
                            summary=f"在 {net_name} 与 3V3 之间补齐 4.7kΩ 上拉电阻",
                            target={"net": net_name},
                            payload={"type": "resistor", "value": "4.7k", "net_a": net_name, "net_b": "3V3"},
                        ),
                    )
                )
            else:
                for r_comp, ohms in pullups:
                    if ohms < 1000 or ohms > 20000:
                        out.append(
                            Finding(
                                id=self._next_id("R06"),
                                rule_id="R06",
                                title="I2C 上拉电阻阻值超出合理区间",
                                severity=Severity.WARNING,
                                location=Location(
                                    designator=r_comp.designator,
                                    net=net_name,
                                    schematic_name=r_comp.schematic_name,
                                    page_name=r_comp.page_name,
                                    primitive_id=r_comp.primitive_id,
                                ),
                                message=f"I2C 上拉电阻 {r_comp.designator} 阻值 {r_comp.value} 超出常规区间（1kΩ–20kΩ，推荐 4.7kΩ）。",
                                evidence=Evidence(
                                    source="deterministic_calc",
                                    calculation=f"R_pullup = {ohms:g}Ω not in [1000Ω, 20000Ω]",
                                ),
                                fix=PatchOp(
                                    action="update_value",
                                    summary=f"将 {r_comp.designator} 调整为 4.7k",
                                    target={"designator": r_comp.designator, "primitiveId": r_comp.primitive_id},
                                    payload={"properties": {"Value": "4.7k"}},
                                ),
                            )
                        )
        return out

    # ---- R07: Voltage Domain Conflict ----
    def r07_voltage_domain_conflict(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for net_name, net in graph.nets.items():
            if net.is_power or net.is_ground:
                continue
            members = graph.components_on_net(net_name)
            if len(members) < 2:
                continue
            # Determine supply voltage of each IC on this signal net
            ic_domains: list[tuple[Component, Pin, float, PartSpec]] = []
            for comp, pin in members:
                spec = self._spec(comp)
                if not spec:
                    continue
                vdd = self._component_supply_voltage(graph, comp, spec)
                if vdd is not None:
                    ic_domains.append((comp, pin, vdd, spec))

            if len(ic_domains) < 2:
                continue
            max_v = max(x[2] for x in ic_domains)
            for comp, pin, vdd, spec in ic_domains:
                v_tol = spec.v_io_max or (vdd + 0.3)
                if max_v > v_tol and not spec.five_v_tolerant:
                    driver = next(x[0] for x in ic_domains if x[2] == max_v)
                    out.append(
                        Finding(
                            id=self._next_id("R07"),
                            rule_id="R07",
                            title="跨电压域直连冲突（存在过压烧毁 IO 风险）",
                            severity=Severity.CRITICAL,
                            location=Location(
                                designator=comp.designator,
                                pin=pin.name or pin.number,
                                net=net_name,
                                schematic_name=comp.schematic_name,
                                page_name=comp.page_name,
                                primitive_id=comp.primitive_id,
                            ),
                            message=(
                                f"信号网络 {net_name} 将 {max_v:g}V 域器件 {driver.designator} 直连至 "
                                f"{vdd:g}V 器件 {comp.designator}.{pin.name}（最大耐受 {v_tol:g}V，非 5V 容忍）。"
                            ),
                            evidence=Evidence(
                                source=spec.source,
                                calculation=f"V_driver={max_v:g}V > V_io_max={v_tol:g}V (5V_tolerant={spec.five_v_tolerant})",
                                quote=spec.notes,
                            ),
                        )
                    )
        return out

    @staticmethod
    def _component_supply_voltage(graph: DesignGraph, comp: Component, spec: PartSpec) -> Optional[float]:
        for p in comp.pins:
            pn = (p.name or "").upper()
            if any(vp.upper() == pn for vp in spec.vdd_pins) or pn in ("VCC", "VDD", "3V3", "5V"):
                v = graph.net_voltage(p.net)
                if v and v > 0:
                    return v
        return None

    # ---- R08: Floating EN / NRST / BOOT Pins ----
    def r08_floating_control_pins(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            spec = self._spec(comp)
            if not spec or not spec.required_pull_pins:
                continue
            for pin in comp.pins:
                pn = (pin.name or "").upper()
                if any(req.upper() == pn for req in spec.required_pull_pins):
                    is_floating = (not pin.net) or len(graph.nets.get(pin.net, type("N", (), {"pins": []})()).pins) <= 1
                    if is_floating and not pin.no_connect:
                        out.append(
                            Finding(
                                id=self._next_id("R08"),
                                rule_id="R08",
                                title="关键控制引脚（EN/NRST/BOOT）悬空",
                                severity=Severity.ERROR,
                                location=Location(
                                    designator=comp.designator,
                                    pin=pin.name or pin.number,
                                    net=pin.net or "<UNCONNECTED>",
                                    schematic_name=comp.schematic_name,
                                    page_name=comp.page_name,
                                    primitive_id=comp.primitive_id,
                                ),
                                message=f"{comp.designator} ({comp.mpn}) 关键引脚 {pin.name}(Pin {pin.number}) 处于悬空状态，可能导致无法启动或随机复位。",
                                evidence=Evidence(source=spec.source, quote=spec.notes),
                                fix=PatchOp(
                                    action="add_component",
                                    summary=f"为 {comp.designator}.{pin.name} 补齐 10kΩ 上拉电阻至供电轨",
                                    target={"designator": comp.designator, "pin": pin.number},
                                    payload={"type": "resistor", "value": "10k", "pin": pin.name},
                                ),
                            )
                        )
        return out

    # ---- R09: USB Type-C CC1/CC2 5.1k Pull-Down ----
    def r09_usbc_cc_pulldown(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            spec = self._spec(comp)
            if not (spec and spec.category == "usb_c"):
                continue
            for cc_name in ("CC1", "CC2"):
                cc_pins = comp.pin_by_name(cc_name)
                if not cc_pins:
                    continue
                pin = cc_pins[0]
                ok = False
                wrong_r: Optional[tuple[Component, float]] = None
                if pin.net:
                    for other, _ in graph.components_on_net(pin.net):
                        if other.prefix != "R" or len(other.pins) < 2:
                            continue
                        other_net = other.pins[1].net if other.pins[0].net == pin.net else other.pins[0].net
                        if other_net and graph.nets.get(other_net) and graph.nets[other_net].is_ground:
                            ohms = parse_resistance(other.value)
                            if ohms and 4800 <= ohms <= 5400:
                                ok = True
                            elif ohms:
                                wrong_r = (other, ohms)
                if not ok:
                    fix = (
                        PatchOp(
                            action="update_value",
                            summary=f"将 {wrong_r[0].designator} 修正为 5.1k",
                            target={"designator": wrong_r[0].designator, "primitiveId": wrong_r[0].primitive_id},
                            payload={"properties": {"Value": "5.1k"}},
                        )
                        if wrong_r
                        else PatchOp(
                            action="add_component",
                            summary=f"在 {comp.designator}.{cc_name} 与 GND 间补齐 5.1kΩ 下拉电阻",
                            target={"designator": comp.designator, "pin": pin.number},
                            payload={"type": "resistor", "value": "5.1k", "net_a": pin.net or cc_name, "net_b": "GND"},
                        )
                    )
                    out.append(
                        Finding(
                            id=self._next_id("R09"),
                            rule_id="R09",
                            title=f"Type-C {cc_name} 缺少 5.1kΩ 下拉电阻",
                            severity=Severity.ERROR,
                            location=Location(
                                designator=comp.designator,
                                pin=cc_name,
                                net=pin.net or "<UNCONNECTED>",
                                schematic_name=comp.schematic_name,
                                page_name=comp.page_name,
                                primitive_id=comp.primitive_id,
                            ),
                            message=(
                                f"Type-C 接口 {comp.designator}.{cc_name} 未接 5.1kΩ 下拉至 GND，"
                                f"使用 C-to-C 线缆时将无法触发 5V VBUS 供电。"
                            ),
                            evidence=Evidence(
                                source="deterministic_calc",
                                calculation="USB-C Sink Rd 规范要求 CC1/CC2 各自独立接 5.1kΩ (±5%) 下拉至 GND",
                            ),
                            fix=fix,
                        )
                    )
        return out

    # ---- R10: IC VDD Decoupling Capacitor ----
    def r10_vdd_decoupling(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            spec = self._spec(comp)
            if not spec or spec.category not in ("mcu", "usb_uart", "sensor"):
                continue
            vdd_nets = {
                p.net
                for p in comp.pins
                if p.net and any(vp.upper() == (p.name or "").upper() for vp in spec.vdd_pins)
            }
            for net_name in sorted(vdd_nets):
                has_decouple = False
                for other, _ in graph.components_on_net(net_name):
                    if other.prefix != "C" or len(other.pins) < 2:
                        continue
                    other_net = other.pins[1].net if other.pins[0].net == net_name else other.pins[0].net
                    if other_net and graph.nets.get(other_net) and graph.nets[other_net].is_ground:
                        cap_f = parse_capacitance(other.value)
                        if cap_f is not None and 10e-9 <= cap_f <= 2.2e-6:
                            has_decouple = True
                            break
                if not has_decouple:
                    out.append(
                        Finding(
                            id=self._next_id("R10"),
                            rule_id="R10",
                            title="芯片供电网络缺少去耦电容",
                            severity=Severity.WARNING,
                            location=Location(
                                designator=comp.designator,
                                net=net_name,
                                schematic_name=comp.schematic_name,
                                page_name=comp.page_name,
                                primitive_id=comp.primitive_id,
                            ),
                            message=f"{comp.designator} 供电网络 {net_name} 未检测到 0.1µF 级去耦电容至 GND。",
                            evidence=Evidence(
                                source="deterministic_calc",
                                calculation=f"网络 {net_name} 无 10nF–2.2uF 对地去耦电容",
                            ),
                            fix=PatchOp(
                                action="add_component",
                                summary=f"在 {net_name} 与 GND 间补齐 100nF 16V 去耦电容",
                                target={"designator": comp.designator, "net": net_name},
                                payload={"type": "capacitor", "value": "100nF 16V", "net_a": net_name, "net_b": "GND"},
                            ),
                        )
                    )
        return out

    # ---- R11: LED Current Limiting ----
    def r11_led_current_limit(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            is_led = comp.prefix in ("LED", "D") and ("LED" in comp.designator.upper() or "LED" in comp.name.upper() or "LED" in comp.value.upper())
            if not is_led or len(comp.pins) < 2:
                continue
            v1 = graph.net_voltage(comp.pins[0].net)
            v2 = graph.net_voltage(comp.pins[1].net)
            if v1 is not None and v2 is not None and abs(v1 - v2) >= 2.2:
                # Directly across power and ground with no series resistor!
                dv = abs(v1 - v2)
                r_std = nearest_standard_value((dv - 2.0) / 0.01, E24_BASE)
                out.append(
                    Finding(
                        id=self._next_id("R11"),
                        rule_id="R11",
                        title="LED 缺少限流电阻（直连电源轨）",
                        severity=Severity.CRITICAL,
                        location=Location(
                            designator=comp.designator,
                            net=comp.pins[0].net or "",
                            schematic_name=comp.schematic_name,
                            page_name=comp.page_name,
                            primitive_id=comp.primitive_id,
                        ),
                        message=f"LED {comp.designator} 直接跨接在 {v1:g}V 与 {v2:g}V 之间，无限流电阻将瞬间烧毁。",
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"ΔV={dv:g}V 直连无串联电阻；按 Vf=2V, If=10mA 需串联 {format_resistance(r_std)}",
                        ),
                    )
                )
        return out

    # ---- R12: Unconnected IC Power/Ground Pins ----
    def r12_unconnected_power_pins(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            spec = self._spec(comp)
            if not spec:
                continue
            pwr_names = {x.upper() for x in (spec.vdd_pins + spec.gnd_pins)}
            if not pwr_names:
                continue
            for pin in comp.pins:
                if (pin.name or "").upper() in pwr_names and not pin.net:
                    out.append(
                        Finding(
                            id=self._next_id("R12"),
                            rule_id="R12",
                            title="芯片电源/地引脚未连接",
                            severity=Severity.CRITICAL,
                            location=Location(
                                designator=comp.designator,
                                pin=pin.name or pin.number,
                                net="<UNCONNECTED>",
                                schematic_name=comp.schematic_name,
                                page_name=comp.page_name,
                                primitive_id=comp.primitive_id,
                            ),
                            message=f"{comp.designator} 电源/地引脚 {pin.name}(Pin {pin.number}) 未连接到网络。",
                            evidence=Evidence(source=spec.source, quote=spec.notes),
                        )
                    )
        return out

    # ---- R13: Charger PROG Resistor (e.g. TP4056) ----
    def r13_charger_prog_resistor(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            spec = self._spec(comp)
            if not (spec and spec.i_prog_formula_k and spec.i_bat_max_a):
                continue
            prog_pins = comp.pin_by_name("PROG", "RPROG", "ISET")
            if not prog_pins or not prog_pins[0].net:
                continue
            prog_net = prog_pins[0].net
            for other, _ in graph.components_on_net(prog_net):
                if other.prefix != "R":
                    continue
                ohms = parse_resistance(other.value)
                if not ohms or ohms <= 0:
                    continue
                i_bat = spec.i_prog_formula_k / ohms
                if i_bat > spec.i_bat_max_a * 1.05:
                    r_min = nearest_standard_value(spec.i_prog_formula_k / spec.i_bat_max_a, E24_BASE)
                    r_str = format_resistance(r_min)
                    out.append(
                        Finding(
                            id=self._next_id("R13"),
                            rule_id="R13",
                            title="充电芯片 PROG 电阻设定电流超标",
                            severity=Severity.CRITICAL,
                            location=Location(
                                designator=other.designator,
                                pin="PROG",
                                net=prog_net,
                                schematic_name=other.schematic_name,
                                page_name=other.page_name,
                                primitive_id=other.primitive_id,
                            ),
                            message=(
                                f"{comp.designator} 编程电阻 {other.designator}={other.value} 对应充电电流 "
                                f"{i_bat:.2f}A，超过芯片上限 {spec.i_bat_max_a:g}A（建议 ≥ {r_str}）。"
                            ),
                            evidence=Evidence(
                                source="deterministic_calc",
                                calculation=f"I_bat = {spec.i_prog_formula_k:g} / {ohms:g} = {i_bat:.2f}A > {spec.i_bat_max_a:g}A",
                            ),
                            fix=PatchOp(
                                action="update_value",
                                summary=f"将 {other.designator} 从 {other.value} 修正为 {r_str}（1.0A 安全上限）",
                                target={"designator": other.designator, "primitiveId": other.primitive_id},
                                payload={"properties": {"Value": r_str}},
                            ),
                        )
                    )
        return out

    # ---- R14: Crystal Load Capacitor Matching ----
    def r14_crystal_load_caps(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            if comp.prefix not in ("Y", "X", "XTAL"):
                continue
            cl_prop = str(comp.properties.get("CL", comp.properties.get("Load Capacitance", "")))
            cl_target_f = parse_capacitance(cl_prop) if cl_prop else None
            if not cl_target_f:
                continue
            cl_pf = cl_target_f * 1e12
            caps_pf: list[float] = []
            for p in comp.pins:
                if not p.net or (graph.nets.get(p.net) and graph.nets[p.net].is_ground):
                    continue
                for other, _ in graph.components_on_net(p.net):
                    if other.prefix == "C":
                        cf = parse_capacitance(other.value)
                        if cf:
                            caps_pf.append(cf * 1e12)
            if len(caps_pf) >= 2:
                c1, c2 = caps_pf[0], caps_pf[1]
                c_eff = (c1 * c2) / (c1 + c2) + 3.0  # 3pF stray
                if abs(c_eff - cl_pf) / cl_pf > 0.25:
                    out.append(
                        Finding(
                            id=self._next_id("R14"),
                            rule_id="R14",
                            title="晶振负载电容不匹配",
                            severity=Severity.WARNING,
                            location=Location(
                                designator=comp.designator,
                                schematic_name=comp.schematic_name,
                                page_name=comp.page_name,
                                primitive_id=comp.primitive_id,
                            ),
                            message=f"晶振 {comp.designator} 标称 CL={cl_pf:g}pF，当前等效负载约 {c_eff:.1f}pF（偏差 > 25%）。",
                            evidence=Evidence(
                                source="deterministic_calc",
                                calculation=f"Ceff = ({c1:g}×{c2:g})/({c1:g}+{c2:g}) + 3pF = {c_eff:.1f}pF vs {cl_pf:g}pF",
                            ),
                        )
                    )
        return out

    # ---- R15: CH340 V3 Pin Connection Check ----
    def r15_ch340_v3_pin(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            if "CH340" not in f"{comp.mpn} {comp.name}".upper():
                continue
            vcc_pins = comp.pin_by_name("VCC", "VDD")
            v3_pins = comp.pin_by_name("V3")
            if not (vcc_pins and v3_pins):
                continue
            vcc_v = graph.net_voltage(vcc_pins[0].net)
            v3_net = v3_pins[0].net
            if vcc_v is None:
                continue
            if vcc_v >= 4.5:
                v3_v = graph.net_voltage(v3_net)
                if v3_v is not None and v3_v >= 4.5:
                    out.append(
                        Finding(
                            id=self._next_id("R15"),
                            rule_id="R15",
                            title="CH340 5V 供电时 V3 引脚误接 5V",
                            severity=Severity.CRITICAL,
                            location=Location(
                                designator=comp.designator,
                                pin="V3",
                                net=v3_net or "",
                                schematic_name=comp.schematic_name,
                                page_name=comp.page_name,
                                primitive_id=comp.primitive_id,
                            ),
                            message=f"{comp.designator} 在 5V 供电下 V3 引脚直连 {v3_net}({v3_v:g}V)，应通过 0.1µF 退耦电容接地，否则会损坏内部 3.3V 稳压器。",
                            evidence=Evidence(
                                source="builtin_parts_db",
                                quote="CH340 Datasheet: 5V 供电时 V3 引脚外接 0.1uF 退耦电容到地；3.3V 供电时 V3 与 VCC 短接。",
                            ),
                        )
                    )
        return out

    # ---- R16: Duplicate Component Designators ----
    def r16_duplicate_designators(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        seen: dict[str, int] = {}
        for comp in graph.components:
            if not comp.designator or comp.designator.endswith("?"):
                continue
            seen[comp.designator] = seen.get(comp.designator, 0) + 1
        for des, cnt in sorted(seen.items()):
            if cnt > 1:
                out.append(
                    Finding(
                        id=self._next_id("R16"),
                        rule_id="R16",
                        title="存在重复器件位号",
                        severity=Severity.ERROR,
                        location=Location(designator=des),
                        message=f"原理图中位号 {des} 重复出现了 {cnt} 次，会导致网表与 BOM 映射冲突。",
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"count({des}) = {cnt} > 1",
                        ),
                    )
                )
        return out

    # ---- R17: UART TX-to-TX / RX-to-RX Miswiring ----
    def r17_uart_tx_rx_crossover(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for net_name, net in graph.nets.items():
            if net.is_power or net.is_ground:
                continue
            members = graph.components_on_net(net_name)
            ic_pins = [(c, p) for c, p in members if c.prefix in ("U", "IC", "J")]
            if len(ic_pins) < 2:
                continue
            tx_devs = [c.designator for c, p in ic_pins if (p.name or "").upper() in ("TX", "TXD", "UART_TX", "UTX")]
            rx_devs = [c.designator for c, p in ic_pins if (p.name or "").upper() in ("RX", "RXD", "UART_RX", "URX")]
            if len(set(tx_devs)) >= 2:
                out.append(
                    Finding(
                        id=self._next_id("R17"),
                        rule_id="R17",
                        title="UART TX 引脚直连未交叉（TX-TX 冲突）",
                        severity=Severity.CRITICAL,
                        location=Location(designator=",".join(sorted(set(tx_devs))), pin="TX", net=net_name),
                        message=f"网络 {net_name} 将多个器件的发送端 ({', '.join(sorted(set(tx_devs)))}) TX 直接短接，UART 通信需 TX 接 RX。",
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"Net {net_name} connects >=2 TX pins: {sorted(set(tx_devs))}",
                        ),
                    )
                )
            if len(set(rx_devs)) >= 2 and not tx_devs:
                out.append(
                    Finding(
                        id=self._next_id("R17"),
                        rule_id="R17",
                        title="UART RX 引脚直连未交叉（RX-RX 悬空）",
                        severity=Severity.ERROR,
                        location=Location(designator=",".join(sorted(set(rx_devs))), pin="RX", net=net_name),
                        message=f"网络 {net_name} 仅连接了多个器件的接收端 ({', '.join(sorted(set(rx_devs)))}) RX，无发送端驱动。",
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"Net {net_name} connects >=2 RX pins with 0 TX pins: {sorted(set(rx_devs))}",
                        ),
                    )
                )
        return out

    # ---- R18: Regulator Output Bulk Capacitor Check ----
    def r18_regulator_output_bulk_cap(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            spec = self._spec(comp)
            if not spec or spec.category not in ("ldo", "buck"):
                continue
            vout_pins = comp.pin_by_name("VOUT", "OUT", "SW")
            if not vout_pins or not vout_pins[0].net:
                continue
            out_net = vout_pins[0].net
            if out_net not in graph.nets or not graph.nets[out_net].is_power:
                continue
            has_bulk = False
            for other, _ in graph.components_on_net(out_net):
                if other.prefix == "C" and len(other.pins) >= 2:
                    other_net = other.pins[1].net if other.pins[0].net == out_net else other.pins[0].net
                    if other_net and graph.nets.get(other_net) and graph.nets[other_net].is_ground:
                        cf = parse_capacitance(other.value)
                        if cf is not None and cf >= 1e-6:
                            has_bulk = True
                            break
            if not has_bulk:
                out.append(
                    Finding(
                        id=self._next_id("R18"),
                        rule_id="R18",
                        title="稳压器输出轨缺少 ≥1µF 滤波/储能电容",
                        severity=Severity.WARNING,
                        location=Location(
                            designator=comp.designator,
                            pin=vout_pins[0].name,
                            net=out_net,
                            schematic_name=comp.schematic_name,
                            page_name=comp.page_name,
                            primitive_id=comp.primitive_id,
                        ),
                        message=f"稳压器 {comp.designator} 输出网络 {out_net} 未检测到 ≥1µF 对地滤波电容，可能导致输出振荡或纹波过大。",
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"Output rail {out_net} has 0 bulk capacitors (>=1uF) to GND",
                        ),
                        fix=PatchOp(
                            action="add_component",
                            summary=f"在 {out_net} 与 GND 间补齐 10uF 16V 输出滤波电容",
                            target={"designator": comp.designator, "net": out_net},
                            payload={"type": "capacitor", "value": "10uF 16V", "net_a": out_net, "net_b": "GND"},
                        ),
                    )
                )
        return out

    # ---- R19: Single-Pin Named Signal Net (Net-Label Typo Detector) ----
    def r19_single_pin_named_signal_net(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for net_name, net in graph.nets.items():
            if net.is_power or net.is_ground:
                continue
            if net_name.startswith("NET_") or net_name.upper().startswith(("NC", "TP", "TEST")):
                continue
            if len(net.pins) == 1:
                des, pnum, pname = net.pins[0]
                out.append(
                    Finding(
                        id=self._next_id("R19"),
                        rule_id="R19",
                        title="命名信号网络仅连接 1 个引脚（疑似网络标签拼写错误）",
                        severity=Severity.WARNING,
                        location=Location(designator=des, pin=pname or pnum, net=net_name),
                        message=f"信号网络 {net_name} 全图仅连接到 {des}.{pname or pnum}，请核查是否遗漏对端连接或网络名拼写不一致。",
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"len(pins({net_name})) == 1 -> ({des}.{pname or pnum})",
                        ),
                    )
                )
        return out

    # ---- R20: Power Rail Short via Zero-Ohm Resistor ----
    def r20_power_rail_short_zero_ohm(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        for comp in graph.components:
            if comp.prefix != "R" or len(comp.pins) < 2:
                continue
            ohms = parse_resistance(comp.value)
            if ohms is None or ohms > 1.0:
                continue
            n1, n2 = comp.pins[0].net, comp.pins[1].net
            v1, v2 = graph.net_voltage(n1), graph.net_voltage(n2)
            if v1 is not None and v2 is not None and abs(v1 - v2) >= 0.5:
                out.append(
                    Finding(
                        id=self._next_id("R20"),
                        rule_id="R20",
                        title="0Ω/超低阻值电阻短接不同电压电源轨",
                        severity=Severity.CRITICAL,
                        location=Location(
                            designator=comp.designator,
                            net=f"{n1}<->{n2}",
                            schematic_name=comp.schematic_name,
                            page_name=comp.page_name,
                            primitive_id=comp.primitive_id,
                        ),
                        message=f"电阻 {comp.designator}({comp.value}) 直接短接了 {n1}({v1:g}V) 与 {n2}({v2:g}V)，上电将导致电源短路烧毁！",
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=f"R={ohms:g}Ω <= 1Ω across |{v1:g}V - {v2:g}V| = {abs(v1-v2):g}V",
                        ),
                    )
                )
        return out

    # ---- R21: LDO Thermal Dissipation & Junction Temperature (Tj) ----
    def r21_ldo_thermal_dissipation(self, graph: DesignGraph) -> list[Finding]:
        out: list[Finding] = []
        t_ambient = 25.0
        for comp in graph.components:
            spec = self._spec(comp)
            if not spec or spec.category != "ldo" or not spec.r_theta_ja:
                continue
            vin_pins = comp.pin_by_name("VIN", "IN", "VCC")
            vout_pins = comp.pin_by_name("VOUT", "OUT")
            if not vin_pins or not vin_pins[0].net:
                continue
            vin = graph.net_voltage(vin_pins[0].net)
            vout = (
                graph.net_voltage(vout_pins[0].net)
                if (vout_pins and vout_pins[0].net)
                else spec.v_out_fixed
            )
            if vin is None or vout is None or vin <= vout:
                continue
            # Allow user override via component property I_LOAD (e.g. "0.5A" or "500mA")
            i_load = spec.i_load_typ_a or 0.3
            raw_iload = str(comp.properties.get("I_LOAD") or comp.properties.get("Load Current") or "").strip()
            if raw_iload:
                import re
                m = re.search(r"(\d+(?:\.\d+)?)\s*(m?)A", raw_iload, re.IGNORECASE)
                if m:
                    i_load = float(m.group(1)) / (1000.0 if m.group(2).lower() == "m" else 1.0)

            p_loss = (vin - vout) * i_load
            tj = t_ambient + p_loss * spec.r_theta_ja
            if tj >= 100.0:
                sev = Severity.CRITICAL if tj >= 125.0 else Severity.WARNING
                out.append(
                    Finding(
                        id=self._next_id("R21"),
                        rule_id="R21",
                        title="LDO 热耗散过大（存在过热烫手/热关断风险）",
                        severity=sev,
                        location=Location(
                            designator=comp.designator,
                            pin=vin_pins[0].name,
                            net=vin_pins[0].net,
                            schematic_name=comp.schematic_name,
                            page_name=comp.page_name,
                            primitive_id=comp.primitive_id,
                        ),
                        message=(
                            f"LDO {comp.designator} ({comp.mpn}) 压差 {vin-vout:.2f}V @ {i_load:g}A，"
                            f"热耗散 {p_loss:.2f}W，估算结温 Tj ≈ {tj:.1f}°C（RθJA={spec.r_theta_ja:g}°C/W），"
                            f"建议改用同步降压 Buck 或降低输入电压。"
                        ),
                        evidence=Evidence(
                            source="deterministic_calc",
                            calculation=(
                                f"Ploss = ({vin:g}V - {vout:g}V) × {i_load:g}A = {p_loss:.2f}W; "
                                f"Tj = 25°C + {p_loss:.2f}W × {spec.r_theta_ja:g}°C/W = {tj:.1f}°C"
                            ),
                        ),
                    )
                )
        return out
