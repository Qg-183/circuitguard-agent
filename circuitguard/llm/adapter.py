"""Multi-model LLM adapter supporting OpenAI-compatible, Anthropic, and local Ollama APIs."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import httpx
import yaml
from dotenv import load_dotenv
from pydantic import BaseModel


class ModelConfig(BaseModel):
    key: str
    vendor: str
    protocol: str = "openai"  # "openai" | "anthropic"
    model: str
    base_url: str
    api_key_env: str = ""
    timeout: float = 60.0
    temperature: Optional[float] = None

    def resolve_api_key(self) -> str:
        if not self.api_key_env:
            return "ollama"  # local endpoint doesn't need real key
        return os.environ.get(self.api_key_env, "").strip()

    def is_configured(self) -> bool:
        if not self.api_key_env:
            return True
        return bool(self.resolve_api_key())


@dataclass
class LlmResponse:
    ok: bool
    content: str = ""
    parsed_json: Optional[Any] = None
    vendor: str = ""
    model: str = ""
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


def load_models_config(config_path: Optional[str | Path] = None) -> tuple[str, dict[str, ModelConfig]]:
    load_dotenv()
    p = Path(config_path) if config_path else Path("models.yaml")
    if not p.exists():
        # Fallback to repo root
        alt = Path(__file__).resolve().parents[2] / "models.yaml"
        if alt.exists():
            p = alt
    if not p.exists():
        return "", {}
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    default_key = os.environ.get("CIRCUITGUARD_DEFAULT_MODEL") or data.get("default_model", "")
    models: dict[str, ModelConfig] = {}
    for k, v in (data.get("models") or {}).items():
        models[k] = ModelConfig(key=k, **v)
    return default_key, models


def extract_json_payload(text: str) -> Optional[Any]:
    """Robustly parse JSON from LLM text (handles markdown ```json fences)."""
    if not text:
        return None
    s = text.strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", s, re.IGNORECASE)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            pass
    # Try first {...} or [...]
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        i, j = s.find(open_ch), s.rfind(close_ch)
        if i != -1 and j > i:
            try:
                return json.loads(s[i : j + 1])
            except json.JSONDecodeError:
                pass
    return None


class ModelAdapter:
    """Unified chat client with retries and JSON parsing across model vendors."""

    def __init__(self, config: ModelConfig, max_retries: int = 2) -> None:
        self.config = config
        self.max_retries = max_retries

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
    ) -> LlmResponse:
        """Plain-text chat completion with temperature auto-fallback and retries."""
        api_key = self.config.resolve_api_key()
        if self.config.api_key_env and not api_key:
            return LlmResponse(
                ok=False,
                vendor=self.config.vendor,
                model=self.config.model,
                error=f"环境变量 {self.config.api_key_env} 未配置",
            )
        eff_temp = self.config.temperature if self.config.temperature is not None else temperature
        last_err = ""
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                if self.config.protocol == "anthropic":
                    resp = self._call_anthropic(api_key, system_prompt, user_prompt, eff_temp)
                else:
                    resp = self._call_openai(api_key, system_prompt, user_prompt, eff_temp)
                resp.latency_ms = int((time.perf_counter() - t0) * 1000)
                if not resp.ok and "only 1 is allowed" in resp.error and eff_temp != 1.0:
                    eff_temp = 1.0
                    continue
                if resp.ok and resp.content.strip():
                    return resp
                last_err = resp.error or "模型返回空内容"
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)
            if attempt < self.max_retries:
                time.sleep(1.0 * (attempt + 1))
        return LlmResponse(ok=False, vendor=self.config.vendor, model=self.config.model, error=last_err)

    def chat_vision(
        self,
        system_prompt: str,
        user_prompt: str,
        image_base64: str,
        mime_type: str = "image/jpeg",
        temperature: float = 0.25,
    ) -> LlmResponse:
        """Multimodal image + text completion for OpenAI-compatible Vision endpoints."""
        api_key = self.config.resolve_api_key()
        if self.config.api_key_env and not api_key:
            return LlmResponse(
                ok=False,
                vendor=self.config.vendor,
                model=self.config.model,
                error=f"环境变量 {self.config.api_key_env} 未配置",
            )
        data_uri = image_base64 if image_base64.startswith("data:") else f"data:{mime_type};base64,{image_base64}"
        url = self.config.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.config.model,
            "temperature": self.config.temperature if self.config.temperature is not None else temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_prompt},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                },
            ],
        }
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=self.config.timeout) as client:
                r = client.post(url, headers=headers, json=payload)
            latency_ms = int((time.perf_counter() - t0) * 1000)
            if r.status_code >= 400:
                return LlmResponse(
                    ok=False,
                    vendor=self.config.vendor,
                    model=self.config.model,
                    latency_ms=latency_ms,
                    error=f"HTTP {r.status_code}: {r.text[:300]}",
                )
            data = r.json()
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            return LlmResponse(
                ok=True,
                content=content,
                vendor=self.config.vendor,
                model=self.config.model,
                latency_ms=latency_ms,
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                raw=data,
            )
        except Exception as exc:  # noqa: BLE001
            return LlmResponse(
                ok=False,
                vendor=self.config.vendor,
                model=self.config.model,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                error=str(exc),
            )

    def stream_chat(
        self,
        system_prompt: str,
        user_prompt: str,
        image_base64: Optional[str] = None,
        temperature: float = 0.25,
    ):
        """Yield text chunks via OpenAI-compatible SSE streaming (supports optional vision image)."""
        api_key = self.config.resolve_api_key()
        if self.config.api_key_env and not api_key:
            raise RuntimeError(f"环境变量 {self.config.api_key_env} 未配置")
        url = self.config.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if image_base64:
            data_uri = image_base64 if image_base64.startswith("data:") else f"data:image/jpeg;base64,{image_base64}"
            user_content: Any = [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ]
        else:
            user_content = user_prompt

        eff_temp = self.config.temperature if self.config.temperature is not None else temperature
        payload = {
            "model": self.config.model,
            "temperature": eff_temp,
            "stream": True,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        with httpx.Client(timeout=self.config.timeout) as client:
            with client.stream("POST", url, headers=headers, json=payload) as r:
                if r.status_code >= 400:
                    err_body = r.read().decode("utf-8", errors="replace")[:300]
                    raise RuntimeError(f"HTTP {r.status_code}: {err_body}")
                for line in r.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        obj = json.loads(data_str)
                        delta = ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content")
                        if delta:
                            yield str(delta)
                    except json.JSONDecodeError:
                        continue

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> LlmResponse:
        api_key = self.config.resolve_api_key()
        if self.config.api_key_env and not api_key:
            return LlmResponse(
                ok=False,
                vendor=self.config.vendor,
                model=self.config.model,
                error=f"环境变量 {self.config.api_key_env} 未配置",
            )

        eff_temp = self.config.temperature if self.config.temperature is not None else temperature
        last_err = ""
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                if self.config.protocol == "anthropic":
                    resp = self._call_anthropic(api_key, system_prompt, user_prompt, eff_temp)
                else:
                    resp = self._call_openai(api_key, system_prompt, user_prompt, eff_temp)
                resp.latency_ms = int((time.perf_counter() - t0) * 1000)
                if not resp.ok and "only 1 is allowed" in resp.error and eff_temp != 1.0:
                    eff_temp = 1.0
                    continue
                if resp.ok:
                    resp.parsed_json = extract_json_payload(resp.content)
                    if resp.parsed_json is not None:
                        return resp
                    last_err = "模型返回非有效 JSON"
                else:
                    last_err = resp.error
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)
            if attempt < self.max_retries:
                time.sleep(0.8 * (attempt + 1))

        return LlmResponse(
            ok=False,
            vendor=self.config.vendor,
            model=self.config.model,
            error=last_err or "未知模型调用失败",
        )

    def _call_openai(
        self, api_key: str, system_prompt: str, user_prompt: str, temperature: float
    ) -> LlmResponse:
        url = self.config.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        body: dict[str, Any] = {
            "model": self.config.model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=self.config.timeout) as client:
            r = client.post(url, headers=headers, json=body)
        if r.status_code >= 400:
            return LlmResponse(
                ok=False,
                vendor=self.config.vendor,
                model=self.config.model,
                error=f"HTTP {r.status_code}: {r.text[:300]}",
            )
        data = r.json()
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        usage = data.get("usage") or {}
        return LlmResponse(
            ok=True,
            content=content,
            vendor=self.config.vendor,
            model=self.config.model,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            raw=data,
        )

    def _call_anthropic(
        self, api_key: str, system_prompt: str, user_prompt: str, temperature: float
    ) -> LlmResponse:
        url = self.config.base_url.rstrip("/") + "/v1/messages"
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.config.model,
            "max_tokens": 2048,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        with httpx.Client(timeout=self.config.timeout) as client:
            r = client.post(url, headers=headers, json=body)
        if r.status_code >= 400:
            return LlmResponse(
                ok=False,
                vendor=self.config.vendor,
                model=self.config.model,
                error=f"HTTP {r.status_code}: {r.text[:300]}",
            )
        data = r.json()
        blocks = data.get("content") or []
        content = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        usage = data.get("usage") or {}
        return LlmResponse(
            ok=True,
            content=content,
            vendor=self.config.vendor,
            model=self.config.model,
            prompt_tokens=int(usage.get("input_tokens") or 0),
            completion_tokens=int(usage.get("output_tokens") or 0),
            raw=data,
        )
