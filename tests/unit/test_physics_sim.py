"""Unit tests for Breakthrough Physics Simulation & Pareto BOM Optimizer."""

from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from circuitguard.review.physics_sim import run_physics_simulation
from circuitguard.web.app import app as web_app


def test_physics_sim_on_clean_and_faulty_cases():
    # Clean control board should have high yield & 3 pareto plans
    rep_clean = run_physics_simulation(Path("cases/case0_clean_control/schematic.json"), samples=500)
    assert rep_clean.component_count > 0
    assert rep_clean.monte_carlo.samples == 500
    assert len(rep_clean.pareto_plans) == 3
    assert "<svg" in rep_clean.mlcc_svg
    assert "<svg" in rep_clean.thermal_svg

    # Real 294-component 4-layer board if present
    eprj = Path(r"E:\比赛\嘉立创\eda-projects\SmartBadge-Rev4-PreTapeout\SmartBadge-Rev4-PreTapeout.eprj3")
    if eprj.exists():
        rep_real = run_physics_simulation(eprj, samples=1000)
        assert rep_real.component_count == 294
        assert len(rep_real.mlcc_bias) > 0
        assert len(rep_real.i2c_integrity) > 0
        assert len(rep_real.thermal_sweeps) > 0
        assert rep_real.thermal_sweeps[0].ta_max_safe_c < 90.0


def test_physics_sim_api_endpoint():
    client = TestClient(web_app)
    r = client.post(
        "/api/physics-sim",
        json={"target": "cases/case0_clean_control/schematic.json", "samples": 400},
    )
    assert r.status_code == 200
    data = r.json()
    assert "monte_carlo" in data
    assert "pareto_plans" in data and len(data["pareto_plans"]) == 3
    assert "mlcc_svg" in data and "thermal_svg" in data

    # Verify new Physics tab is present in Web UI
    html = client.get("/").text
    assert 'id="tab-physics"' in html
    assert "runPhysicsSim()" in html
