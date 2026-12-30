"""Bridge for driving JLCEDA Pro / EasyEDA Pro CLI with JSON envelope parsing."""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from circuitguard.eda.detector import EdaInstallation, detect_eda_cli

JS_DIR = Path(__file__).parent / "js"


class EdaBridgeError(RuntimeError):
    """Raised when an EDA CLI invocation fails or returns ok=false."""

    def __init__(self, message: str, raw: Optional[dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.raw = raw or {}


@dataclass
class CliResponse:
    ok: bool
    value: Any = None
    error: Any = None
    logs: list[Any] = field(default_factory=list)
    duration_ms: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


class EdaBridge:
    """Safe wrapper around `lceda-pro` / `easyeda-pro` CLI."""

    def __init__(
        self,
        executable: Optional[str | Path] = None,
        evidence_dir: Optional[Path] = None,
        timeout: float = 60.0,
    ) -> None:
        if executable:
            self.installation = detect_eda_cli(str(executable))
            if self.installation is None:
                raise EdaBridgeError(f"指定的嘉立创EDA可执行文件无效: {executable}")
        else:
            self.installation = detect_eda_cli()
            if self.installation is None:
                raise EdaBridgeError(
                    "未检测到本地嘉立创EDA专业版客户端（lceda-pro / easyeda-pro）。"
                    "请先安装 4.1.70+ 版本或通过环境变量 LCEDA_PRO_PATH 指定路径。"
                )
        self.exe = str(self.installation.executable)
        self.evidence_dir = evidence_dir
        self.timeout = timeout
        self._owned_sessions: set[str] = set()
        self._step_counter = 0

    def _save_evidence(self, name: str, payload: Any) -> None:
        if not self.evidence_dir:
            return
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self._step_counter += 1
        out = self.evidence_dir / f"eda_{self._step_counter:02d}_{name}.json"
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _run_json(self, args: list[str], tag: str = "cmd", timeout: Optional[float] = None) -> CliResponse:
        cmd = [self.exe, *args]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout or self.timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise EdaBridgeError(f"EDA CLI 命令超时 ({tag}): {' '.join(args)}") from exc
        except OSError as exc:
            raise EdaBridgeError(f"无法执行 EDA CLI ({self.exe}): {exc}") from exc

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        parsed = self._extract_json(stdout)
        if parsed is None:
            raise EdaBridgeError(
                f"EDA CLI 返回非 JSON 输出 (exit={proc.returncode}, tag={tag}): {stdout[:400]} {stderr[:200]}"
            )

        resp = CliResponse(
            ok=bool(parsed.get("ok", False)),
            value=parsed.get("value"),
            error=parsed.get("error"),
            logs=parsed.get("logs") or [],
            duration_ms=int(parsed.get("durationMs") or 0),
            raw=parsed,
        )
        self._save_evidence(tag, {"args": args, "response": parsed})
        return resp

    @staticmethod
    def _extract_json(text: str) -> Optional[dict[str, Any]]:
        if not text:
            return None
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        # Fallback: locate last top-level JSON object line
        for line in reversed(text.splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        return obj
                except json.JSONDecodeError:
                    continue
        return None

    # ---- Diagnostics & Metadata ----

    def doctor(self) -> CliResponse:
        return self._run_json(["doctor"], tag="doctor", timeout=15.0)

    def mode_query(self) -> CliResponse:
        return self._run_json(["mode", "query"], tag="mode_query", timeout=15.0)

    def session_list(self) -> CliResponse:
        return self._run_json(["session", "list"], tag="session_list", timeout=15.0)

    def get_alive_user_session(self) -> Optional[str]:
        """Return the sessionId of an already-open, logged-in user desktop window (if any)."""
        resp = self.session_list()
        if not resp.ok or not isinstance(resp.value, list):
            return None
        for s in resp.value:
            if isinstance(s, dict) and s.get("status") == "alive" and s.get("origin") == "user":
                sid = s.get("sessionId")
                if sid:
                    return str(sid)
        return None

    def doc_api_search(self, keyword: str) -> CliResponse:
        return self._run_json(["doc", "api", "--search", keyword], tag=f"doc_search_{keyword}", timeout=20.0)

    def format_validate(self, file_path: str | Path, lenient: bool = True) -> CliResponse:
        """Run `lceda-pro format validate` on an .esch2/.epcb2/.epan2 source file (works offline)."""
        args = ["format", "validate", "--file", Path(file_path).resolve().as_posix()]
        if lenient:
            args.append("--lenient")
        return self._run_json(args, tag="format_validate", timeout=30.0)

    def verify_required_apis(self) -> dict[str, bool]:
        """Verify that key APIs exist in the installed client version."""
        checks = {
            "SCH_SourcePrimitiveComponent": "SCH_SourcePrimitiveComponent",
            "SCH_SourcePin": "SCH_SourcePin",
            "SCH_Document": "SCH_Document",
            "SCH_Drc": "SCH_Drc",
            "SCH_Netlist": "SCH_Netlist",
            "SCH_ManufactureData": "SCH_ManufactureData",
        }
        result: dict[str, bool] = {}
        for key, kw in checks.items():
            resp = self.doc_api_search(kw)
            matches = (resp.value or {}).get("matches", []) if resp.ok and isinstance(resp.value, dict) else []
            result[key] = any(m.get("name") == key for m in matches)
        return result

    # ---- Session Lifecycle ----

    def open_project(self, project_path: str | Path, headless: bool = False) -> str:
        """Open a local .eprj3 folder project and return its session ID."""
        norm_path = Path(project_path).resolve().as_posix()
        args = ["open", "--path", norm_path]
        if headless:
            args.append("--headless")
        else:
            args.append("--no-headless")
        resp = self._run_json(args, tag="open_project", timeout=45.0)
        if not resp.ok:
            raise EdaBridgeError(f"打开工程失败: {resp.error or resp.raw}", resp.raw)
        val = resp.value
        session_id = val.get("sessionId") if isinstance(val, dict) else str(val)
        if not session_id:
            raise EdaBridgeError("打开工程未返回有效的 sessionId", resp.raw)
        self._owned_sessions.add(session_id)
        return session_id

    def close_session(self, session_id: str, destroy: bool = True) -> None:
        """Close ONLY a session created by this bridge (never close user-opened windows)."""
        if session_id not in self._owned_sessions:
            return
        args = ["session", "close", "--session", session_id]
        if destroy:
            args.append("--destroy")
        try:
            self._run_json(args, tag="close_session", timeout=20.0)
        finally:
            self._owned_sessions.discard(session_id)

    def close_all_owned_sessions(self) -> None:
        for sid in list(self._owned_sessions):
            self.close_session(sid, destroy=True)

    # ---- JavaScript Invocation ----

    def invoke_code(
        self,
        session_id: str,
        js_code: str,
        args_obj: Optional[dict[str, Any]] = None,
        tag: str = "invoke",
        timeout: Optional[float] = None,
    ) -> CliResponse:
        """Execute JS code inside the editor session via temporary --code-file."""
        tmp_dir = self.evidence_dir or (Path(__file__).resolve().parents[2] / "runs" / ".tmp")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        final_code = (
            f"const args = {json.dumps(args_obj, ensure_ascii=False)};\n{js_code}"
            if args_obj is not None
            else js_code
        )
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".js", encoding="utf-8", dir=str(tmp_dir), delete=False
        ) as tmp:
            tmp.write(final_code)
            tmp_path = Path(tmp.name)

        try:
            cli_args = [
                "invoke",
                "--session",
                session_id,
                "--code-file",
                tmp_path.as_posix(),
            ]
            resp = self._run_json(cli_args, tag=tag, timeout=timeout)
            if not resp.ok:
                raise EdaBridgeError(f"EDA invoke 失败 ({tag}): {resp.error or resp.raw}", resp.raw)
            return resp
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    def invoke_template(
        self,
        session_id: str,
        template_name: str,
        args_obj: Optional[dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> CliResponse:
        template_path = JS_DIR / template_name
        if not template_path.exists():
            raise EdaBridgeError(f"JS 模板不存在: {template_path}")
        js_code = template_path.read_text(encoding="utf-8")
        return self.invoke_code(
            session_id=session_id,
            js_code=js_code,
            args_obj=args_obj,
            tag=template_path.stem,
            timeout=timeout,
        )
