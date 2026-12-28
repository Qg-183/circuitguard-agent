"""Built-in verified hardware component knowledge base (fallback & ground-truth)."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class PartSpec(BaseModel):
    mpn_patterns: list[str]
    category: str  # ldo | buck | charger | mcu | usb_uart | usb_c | sensor | led | crystal
    v_in_min: Optional[float] = None
    v_in_max: Optional[float] = None
    v_out_fixed: Optional[float] = None
    v_fb: Optional[float] = None  # feedback reference voltage for adjustable regulators
    v_dropout: Optional[float] = None
    r_theta_ja: Optional[float] = None  # Junction-to-ambient thermal resistance (°C/W)
    i_load_typ_a: Optional[float] = None  # Typical load current for thermal estimation (A)
    v_io_max: Optional[float] = None
    five_v_tolerant: bool = False
    i_prog_formula_k: Optional[float] = None  # e.g. TP4056: I_bat(A) = 1200 / R_prog(ohm)
    i_bat_max_a: Optional[float] = None
    required_connected_pins: list[str] = Field(default_factory=list)
    required_pull_pins: list[str] = Field(default_factory=list)  # EN, BOOT, NRST must not float
    vdd_pins: list[str] = Field(default_factory=list)
    gnd_pins: list[str] = Field(default_factory=list)
    crystal_cl_pf: Optional[float] = None
    notes: str = ""
    source: str = "builtin_parts_db"


BUILTIN_PARTS: list[PartSpec] = [
    PartSpec(
        mpn_patterns=["MP1584", "MP1584EN"],
        category="buck",
        v_in_min=4.5,
        v_in_max=28.0,
        v_fb=0.8,
        required_pull_pins=["EN"],
        vdd_pins=["VIN"],
        gnd_pins=["GND"],
        notes="MP1584EN 3A Buck Converter: Vfb=0.8V, Vout = 0.8 * (1 + R1/R2), Vin_max=28V.",
    ),
    PartSpec(
        mpn_patterns=["SY8089", "SY8088"],
        category="buck",
        v_in_min=2.7,
        v_in_max=5.5,
        v_fb=0.6,
        required_pull_pins=["EN"],
        vdd_pins=["IN", "VIN"],
        gnd_pins=["GND"],
        notes="SY8089 2A Buck: Vfb=0.6V, Vin_max=5.5V.",
    ),
    PartSpec(
        mpn_patterns=["AMS1117-3.3", "AMS1117_3.3"],
        category="ldo",
        v_in_min=4.5,
        v_in_max=15.0,
        v_out_fixed=3.3,
        v_dropout=1.1,
        r_theta_ja=70.0,
        i_load_typ_a=0.5,
        vdd_pins=["VIN", "IN"],
        gnd_pins=["GND", "ADJ"],
        notes="AMS1117-3.3 LDO: Vdropout~1.1V (Vin >= 4.4V), Vin_max=15V.",
    ),
    PartSpec(
        mpn_patterns=["ME6211", "ME6211C33"],
        category="ldo",
        v_in_min=3.5,
        v_in_max=6.0,
        v_out_fixed=3.3,
        v_dropout=0.12,
        r_theta_ja=200.0,
        i_load_typ_a=0.25,
        required_pull_pins=["CE", "EN"],
        vdd_pins=["VIN"],
        gnd_pins=["VSS", "GND"],
        notes="ME6211C33 LDO: Vin_max=6.0V, low dropout 120mV.",
    ),
    PartSpec(
        mpn_patterns=["TP4056", "TC4056"],
        category="charger",
        v_in_min=4.0,
        v_in_max=8.0,
        i_prog_formula_k=1200.0,
        i_bat_max_a=1.0,
        vdd_pins=["VCC"],
        gnd_pins=["GND"],
        notes="TP4056 1A Li-ion charger: I_bat(A) = 1200 / R_prog(ohm), max 1.0A (R_prog >= 1.2k).",
    ),
    PartSpec(
        mpn_patterns=["ESP32-C3", "ESP32-S3", "ESP32"],
        category="mcu",
        v_in_min=3.0,
        v_in_max=3.6,
        v_io_max=3.6,
        five_v_tolerant=False,
        required_pull_pins=["EN", "CHIP_PU", "BOOT", "GPIO9", "GPIO0"],
        vdd_pins=["VDD", "3V3", "VDD3P3", "VDD3P3_CPU", "VDD3P3_RTC"],
        gnd_pins=["GND"],
        notes="ESP32 series: 3.3V only, NOT 5V-tolerant! EN/CHIP_PU must be pulled up.",
    ),
    PartSpec(
        mpn_patterns=["STM32F103", "STM32F405", "STM32G0"],
        category="mcu",
        v_in_min=2.0,
        v_in_max=3.6,
        v_io_max=3.6,
        five_v_tolerant=False,
        required_pull_pins=["NRST", "BOOT0"],
        vdd_pins=["VDD", "VDD_1", "VDD_2", "VDD_3", "VDDA"],
        gnd_pins=["VSS", "VSS_1", "VSS_2", "VSS_3", "VSSA", "GND"],
        notes="STM32 MCU: 3.3V VDD, NRST/BOOT0 must be properly terminated, all VDD pins connected.",
    ),
    PartSpec(
        mpn_patterns=["CH340C", "CH340G", "CH340N", "CH340E"],
        category="usb_uart",
        v_in_min=3.3,
        v_in_max=5.5,
        v_io_max=5.5,
        five_v_tolerant=True,
        vdd_pins=["VCC"],
        gnd_pins=["GND"],
        notes="CH340 USB-UART: at 5V VCC, V3 pin must decouple to GND via 0.1uF; at 3.3V VCC, V3 connects to 3.3V.",
    ),
    PartSpec(
        mpn_patterns=["TYPE-C", "USB-C", "USBC", "TYPE_C", "USB_C"],
        category="usb_c",
        v_in_max=20.0,
        notes="USB Type-C Sink requires 5.1k pull-down resistors on both CC1 and CC2 to GND.",
    ),
    PartSpec(
        mpn_patterns=["SHT30", "BME280", "MPU6050", "OLED", "SSD1306", "AT24C"],
        category="sensor",
        v_in_min=2.4,
        v_in_max=3.6,
        v_io_max=3.6,
        five_v_tolerant=False,
        vdd_pins=["VDD", "VCC"],
        gnd_pins=["GND"],
        notes="Standard 3.3V I2C peripheral.",
    ),
    PartSpec(
        mpn_patterns=["HC-SR04", "5V_MOD", "ARDUINO_5V", "MAX485"],
        category="sensor",
        v_in_min=4.5,
        v_in_max=5.5,
        v_io_max=5.5,
        five_v_tolerant=True,
        vdd_pins=["VCC"],
        gnd_pins=["GND"],
        notes="5V logic output module (drives 5V high).",
    ),
]


def lookup_builtin_part(mpn: str, name: str = "", value: str = "") -> Optional[PartSpec]:
    """Match a component against the built-in verified knowledge base."""
    haystack = f"{mpn} {name} {value}".upper()
    for spec in BUILTIN_PARTS:
        for pat in spec.mpn_patterns:
            if pat.upper() in haystack:
                return spec
    return None
