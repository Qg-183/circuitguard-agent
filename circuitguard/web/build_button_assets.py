"""Generate bespoke PCB microcircuit graphic button images (SVG) with crisp Chinese labels."""

from __future__ import annotations

from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent / "static" / "assets" / "buttons"

THEMES: dict[str, dict[str, str]] = {
    "cyan": {
        "bg1": "#08172b",
        "bg2": "#0b2540",
        "stroke": "#22d3ee",
        "glow": "#06b6d4",
        "trace": "#0ea5e9",
        "via": "#67e8f9",
        "gold": "#f59e0b",
        "sub": "#93c5fd",
    },
    "emerald": {
        "bg1": "#071d1a",
        "bg2": "#0b2f26",
        "stroke": "#10b981",
        "glow": "#34d399",
        "trace": "#059669",
        "via": "#6ee7b7",
        "gold": "#f59e0b",
        "sub": "#a7f3d0",
    },
    "gold": {
        "bg1": "#1f1508",
        "bg2": "#33220a",
        "stroke": "#f59e0b",
        "glow": "#fbbf24",
        "trace": "#d97706",
        "via": "#fde68a",
        "gold": "#fb923c",
        "sub": "#fde68a",
    },
    "violet": {
        "bg1": "#14102b",
        "bg2": "#211847",
        "stroke": "#a78bfa",
        "glow": "#8b5cf6",
        "trace": "#6366f1",
        "via": "#ddd6fe",
        "gold": "#22d3ee",
        "sub": "#c4b5fd",
    },
    "rose": {
        "bg1": "#210c14",
        "bg2": "#36111f",
        "stroke": "#f43f5e",
        "glow": "#fb7185",
        "trace": "#e11d48",
        "via": "#fda4af",
        "gold": "#f59e0b",
        "sub": "#fecdd3",
    },
}


def make_hero_pcb_button(
    filename: str,
    title: str,
    subtitle: str,
    theme_key: str,
    icon_svg: str,
    w: int = 260,
    h: int = 76,
) -> Path:
    t = THEMES[theme_key]
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{t['bg1']}"/>
      <stop offset="100%" stop-color="{t['bg2']}"/>
    </linearGradient>
    <linearGradient id="edge" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{t['stroke']}" stop-opacity="0.95"/>
      <stop offset="55%" stop-color="{t['gold']}" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="{t['stroke']}" stop-opacity="0.85"/>
    </linearGradient>
    <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.14"/>
      <stop offset="45%" stop-color="#ffffff" stop-opacity="0.02"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <filter id="glow"><feGaussianBlur stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
  </defs>
  <!-- Chamfered PCB Substrate -->
  <path d="M12,2 L{w-18},2 L{w-2},18 L{w-2},{h-12} Q{w-2},{h-2} {w-12},{h-2} L18,{h-2} L2,{h-18} L2,12 Q2,2 12,2 Z" fill="url(#bg)" stroke="url(#edge)" stroke-width="1.8"/>
  <path d="M12,3 L{w-18},3 L{w-3},18 L{w-3},{h//2} L3,{h//2} L3,12 Q3,3 12,3 Z" fill="url(#gloss)"/>

  <!-- Background PCB Copper Traces & ENIG Vias -->
  <g stroke="{t['trace']}" stroke-width="1.2" fill="none" opacity="0.42">
    <path d="M150,10 L185,10 L198,23 L{w-14},23"/>
    <path d="M168,{h-10} L204,{h-10} L216,{h-22} L{w-12},{h-22}"/>
    <path d="M{w-38},2 L{w-38},14 L{w-26},26"/>
    <path d="M74,10 L96,10 L104,18"/>
    <path d="M74,{h-10} L112,{h-10} L124,{h-22}"/>
  </g>
  <!-- Gold ENIG Pads & Vias -->
  <g>
    <circle cx="150" cy="10" r="2.6" fill="{t['bg1']}" stroke="{t['gold']}" stroke-width="1.4"/>
    <circle cx="168" cy="{h-10}" r="2.6" fill="{t['bg1']}" stroke="{t['via']}" stroke-width="1.4"/>
    <circle cx="{w-14}" cy="23" r="2.8" fill="{t['bg1']}" stroke="{t['via']}" stroke-width="1.5"/>
    <circle cx="{w-12}" cy="{h-22}" r="2.6" fill="{t['bg1']}" stroke="{t['gold']}" stroke-width="1.4"/>
    <!-- Right-edge gold fingers -->
    <rect x="{w-8}" y="31" width="5" height="3" rx="1" fill="{t['gold']}" opacity="0.85"/>
    <rect x="{w-8}" y="37" width="5" height="3" rx="1" fill="{t['gold']}" opacity="0.85"/>
    <rect x="{w-8}" y="43" width="5" height="3" rx="1" fill="{t['gold']}" opacity="0.85"/>
  </g>

  <!-- Left IC Chip Badge Socket -->
  <g transform="translate(14,13)">
    <!-- IC Pins -->
    <g stroke="{t['gold']}" stroke-width="1.6" opacity="0.85">
      <line x1="10" y1="-3" x2="10" y2="2"/><line x1="20" y1="-3" x2="20" y2="2"/><line x1="30" y1="-3" x2="30" y2="2"/><line x1="40" y1="-3" x2="40" y2="2"/>
      <line x1="10" y1="48" x2="10" y2="53"/><line x1="20" y1="48" x2="20" y2="53"/><line x1="30" y1="48" x2="30" y2="53"/><line x1="40" y1="48" x2="40" y2="53"/>
      <line x1="-3" y1="12" x2="2" y2="12"/><line x1="-3" y1="25" x2="2" y2="25"/><line x1="-3" y1="38" x2="2" y2="38"/>
      <line x1="48" y1="12" x2="53" y2="12"/><line x1="48" y1="25" x2="53" y2="25"/><line x1="48" y1="38" x2="53" y2="38"/>
    </g>
    <rect x="2" y="2" width="46" height="46" rx="10" fill="#050b18" stroke="{t['stroke']}" stroke-width="1.6"/>
    <g transform="translate(13,13)" stroke="{t['via']}" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" filter="url(#glow)">
      {icon_svg}
    </g>
  </g>

  <!-- Crisp Chinese Title & Subtitle baked directly into button image -->
  <text x="80" y="36" fill="#ffffff" font-family="Microsoft YaHei UI, PingFang SC, Segoe UI, sans-serif" font-size="18" font-weight="800" letter-spacing="0.8">{title}</text>
  <text x="80" y="57" fill="{t['sub']}" font-family="Microsoft YaHei UI, PingFang SC, Segoe UI, sans-serif" font-size="12" font-weight="600" opacity="0.92">{subtitle}</text>
</svg>
'''
    out = OUT_DIR / filename
    out.write_text(svg, encoding="utf-8")
    return out


def make_compact_pcb_button(
    filename: str,
    label: str,
    theme_key: str,
    w: int = 168,
    h: int = 44,
    font_size: int = 14,
) -> Path:
    t = THEMES[theme_key]
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{t['bg1']}"/>
      <stop offset="100%" stop-color="{t['bg2']}"/>
    </linearGradient>
    <linearGradient id="edge" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{t['stroke']}"/>
      <stop offset="50%" stop-color="{t['gold']}" stop-opacity="0.7"/>
      <stop offset="100%" stop-color="{t['stroke']}"/>
    </linearGradient>
  </defs>
  <path d="M9,2 L{w-13},2 L{w-2},13 L{w-2},{h-9} Q{w-2},{h-2} {w-9},{h-2} L13,{h-2} L2,{h-13} L2,9 Q2,2 9,2 Z" fill="url(#bg)" stroke="url(#edge)" stroke-width="1.5"/>
  <!-- Left & Right Microcircuit Traces -->
  <g stroke="{t['trace']}" stroke-width="1.1" fill="none" opacity="0.55">
    <path d="M6,{h//2} L18,{h//2} L23,{h//2-6}"/>
    <path d="M{w-6},{h//2} L{w-18},{h//2} L{w-23},{h//2+6}"/>
  </g>
  <circle cx="23" cy="{h//2-6}" r="2.2" fill="{t['bg1']}" stroke="{t['gold']}" stroke-width="1.3"/>
  <circle cx="{w-23}" cy="{h//2+6}" r="2.2" fill="{t['bg1']}" stroke="{t['via']}" stroke-width="1.3"/>
  <rect x="6" y="{h//2-1.5}" width="4" height="3" rx="1" fill="{t['gold']}"/>
  <rect x="{w-10}" y="{h//2-1.5}" width="4" height="3" rx="1" fill="{t['via']}"/>
  <text x="{w//2}" y="{h//2 + 5}" text-anchor="middle" fill="#f8fafc" font-family="Microsoft YaHei UI, PingFang SC, Segoe UI, sans-serif" font-size="{font_size}" font-weight="700" letter-spacing="0.4">{label}</text>
</svg>
'''
    out = OUT_DIR / filename
    out.write_text(svg, encoding="utf-8")
    return out


def build_all() -> list[Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    built: list[Path] = []

    # 4 Main Hero Circuit Image Buttons
    built.append(make_hero_pcb_button(
        "btn_scan.svg", "扫描体检", "19ms 只读诊断", "cyan",
        '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/><path d="M11 8v6M8 11h6"/>',
    ))
    built.append(make_hero_pcb_button(
        "btn_fix.svg", "一键修复", "事务闭环 · 自动回滚", "emerald",
        '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    ))
    built.append(make_hero_pcb_button(
        "btn_whatif.svg", "升压推演", "What-If 冲击预测", "gold",
        '<path d="M13 2 4 14h7l-1 8 10-12h-7l0-8Z"/>',
    ))
    built.append(make_hero_pcb_button(
        "btn_copilot.svg", "AI 副驾驶", "看图问答 · 立创替料", "violet",
        '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M9 9h6v6H9z"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M1 9h3M1 15h3M20 9h3M20 15h3"/>',
    ))

    # Action & Control Circuit Image Buttons
    built.append(make_compact_pcb_button("btn_run_whatif.svg", "开始升压推演", "gold", w=178, h=44, font_size=14))
    built.append(make_compact_pcb_button("btn_send_chat.svg", "发送提问", "emerald", w=132, h=44, font_size=14))
    built.append(make_compact_pcb_button("btn_run_bench.svg", "并发重跑评测", "cyan", w=168, h=40, font_size=13))
    built.append(make_compact_pcb_button("btn_refresh_hist.svg", "刷新历史列表", "cyan", w=156, h=40, font_size=13))
    built.append(make_compact_pcb_button("btn_clear_img.svg", "移除图片", "rose", w=120, h=38, font_size=13))

    # What-If Presets
    built.append(make_compact_pcb_button("btn_preset_5_24.svg", "5V → 24V", "gold", w=126, h=38, font_size=13))
    built.append(make_compact_pcb_button("btn_preset_12_24.svg", "12V → 24V", "gold", w=132, h=38, font_size=13))
    built.append(make_compact_pcb_button("btn_preset_3v3_5.svg", "3V3 → 5V", "cyan", w=126, h=38, font_size=13))

    # AI Copilot Quick Ask Presets
    built.append(make_compact_pcb_button("btn_ask_burn.svg", "为何会烧板？", "rose", w=150, h=38, font_size=13))
    built.append(make_compact_pcb_button("btn_ask_bom.svg", "立创替料清单", "gold", w=154, h=38, font_size=13))
    built.append(make_compact_pcb_button("btn_ask_check.svg", "打板检查清单", "emerald", w=154, h=38, font_size=13))
    built.append(make_compact_pcb_button("btn_ask_volt.svg", "升压耐受评估", "violet", w=154, h=38, font_size=13))

    print(f"Generated {len(built)} bespoke PCB graphic button images in {OUT_DIR}")
    return built


if __name__ == "__main__":
    build_all()
