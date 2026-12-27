"""Unit tests for DesignGraph value parsers, power tree, and deterministic rules R01-R14."""

from circuitguard.graph.extractor import build_graph_from_raw
from circuitguard.graph.model import parse_capacitance, parse_resistance, parse_voltage_rating
from circuitguard.review.rules import RuleEngine


def test_value_parsers():
    assert parse_resistance("4.7kΩ") == 4700.0
    assert parse_resistance("4K7") == 4700.0
    assert parse_resistance("220R") == 220.0
    assert parse_resistance("1M") == 1_000_000.0
    assert abs(parse_capacitance("100nF") - 1e-7) < 1e-12
    assert abs(parse_capacitance("10uF 25V") - 1e-5) < 1e-10
    assert parse_voltage_rating("10uF 6.3V") == 6.3


def test_case1_power_and_charger_bugs():
    raw = {
        "project": {"uuid": "p1", "name": "case1_power"},
        "schematics": [
            {
                "name": "Schematic1",
                "pages": [
                    {
                        "name": "P1",
                        "components": [
                            {
                                "primitiveId": "u1",
                                "designator": "U1",
                                "name": "MP1584EN",
                                "mpn": "MP1584EN",
                                "pins": [
                                    {"number": "1", "name": "VIN", "net": "12V"},
                                    {"number": "2", "name": "FB", "net": "FB_NET"},
                                    {"number": "3", "name": "EN", "net": "12V"},
                                    {"number": "4", "name": "GND", "net": "GND"},
                                ],
                            },
                            # Wrong R1=35k with R2=10k -> 0.8*(1+3.5)=3.6V instead of 3.3V!
                            {
                                "primitiveId": "r1",
                                "designator": "R1",
                                "value": "35k",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "3V3"},
                                    {"number": "2", "name": "2", "net": "FB_NET"},
                                ],
                            },
                            {
                                "primitiveId": "r2",
                                "designator": "R2",
                                "value": "10k",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "FB_NET"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                            # 6.3V cap on 12V rail -> R01 CRITICAL
                            {
                                "primitiveId": "c1",
                                "designator": "C1",
                                "value": "10uF 6.3V",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "12V"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                            # TP4056 with R_prog = 600R -> 2.0A > 1.0A -> R13 CRITICAL
                            {
                                "primitiveId": "u2",
                                "designator": "U2",
                                "name": "TP4056",
                                "mpn": "TP4056",
                                "pins": [
                                    {"number": "1", "name": "VCC", "net": "5V"},
                                    {"number": "2", "name": "PROG", "net": "PROG_NET"},
                                    {"number": "3", "name": "GND", "net": "GND"},
                                ],
                            },
                            {
                                "primitiveId": "r3",
                                "designator": "R3",
                                "value": "600R",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "PROG_NET"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    graph = build_graph_from_raw(raw)
    findings = RuleEngine().run_all(graph)
    rule_ids = {f.rule_id for f in findings}
    assert {"R01", "R03", "R13"}.issubset(rule_ids)
    # Check auto-fix suggestions exist
    r03 = next(f for f in findings if f.rule_id == "R03")
    assert r03.fix is not None and r03.fix.payload["properties"]["Value"] in {"30.9k", "31.6k"}
    r13 = next(f for f in findings if f.rule_id == "R13")
    assert r13.fix is not None and r13.fix.payload["properties"]["Value"] == "1.2k"


def test_case2_mcu_i2c_5v_conflict_and_floating_en():
    raw = {
        "project": {"uuid": "p2", "name": "case2_mcu"},
        "schematics": [
            {
                "name": "Schematic1",
                "pages": [
                    {
                        "name": "P1",
                        "components": [
                            {
                                "primitiveId": "u1",
                                "designator": "U1",
                                "mpn": "ESP32-C3",
                                "pins": [
                                    {"number": "1", "name": "VDD", "net": "3V3"},
                                    {"number": "2", "name": "GND", "net": "GND"},
                                    {"number": "3", "name": "EN", "net": None},  # floating -> R08
                                    {"number": "4", "name": "SDA", "net": "I2C_SDA"},  # no pull-up -> R05
                                    {"number": "5", "name": "SCL", "net": "I2C_SCL"},  # no pull-up -> R05
                                    {"number": "6", "name": "GPIO4", "net": "ECHO_SIG"},  # 5V conflict -> R07
                                ],
                            },
                            {
                                "primitiveId": "u2",
                                "designator": "U2",
                                "mpn": "HC-SR04",
                                "pins": [
                                    {"number": "1", "name": "VCC", "net": "5V"},
                                    {"number": "2", "name": "GND", "net": "GND"},
                                    {"number": "3", "name": "ECHO", "net": "ECHO_SIG"},
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    graph = build_graph_from_raw(raw)
    findings = RuleEngine().run_all(graph)
    rule_ids = {f.rule_id for f in findings}
    assert {"R05", "R07", "R08", "R10"}.issubset(rule_ids)


def test_case0_clean_circuit_zero_false_positives():
    raw = {
        "project": {"uuid": "p0", "name": "case0_clean"},
        "schematics": [
            {
                "name": "Schematic1",
                "pages": [
                    {
                        "name": "P1",
                        "components": [
                            {
                                "primitiveId": "j1",
                                "designator": "J1",
                                "mpn": "TYPE-C-16P",
                                "pins": [
                                    {"number": "A5", "name": "CC1", "net": "CC1"},
                                    {"number": "B5", "name": "CC2", "net": "CC2"},
                                    {"number": "A4", "name": "VBUS", "net": "5V"},
                                    {"number": "A1", "name": "GND", "net": "GND"},
                                ],
                            },
                            {
                                "primitiveId": "r_cc1",
                                "designator": "R1",
                                "value": "5.1k",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "CC1"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                            {
                                "primitiveId": "r_cc2",
                                "designator": "R2",
                                "value": "5.1k",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "CC2"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                            {
                                "primitiveId": "c1",
                                "designator": "C1",
                                "value": "100nF 16V",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "5V"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    graph = build_graph_from_raw(raw)
    findings = RuleEngine().run_all(graph)
    assert findings == []
