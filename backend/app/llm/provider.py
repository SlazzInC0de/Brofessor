"""
One interface over several LLM APIs. Every call returns text plus token usage and latency,
which the eval harness aggregates. All providers are asked for JSON.
"""
from __future__ import annotations
import asyncio, base64, json, os, re, time
from dataclasses import dataclass
import httpx
from app import config


@dataclass
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    queued_s: float = 0.0        # of latency_s: time spent waiting for the rate limiter (free-tier queueing, not the model)


class RateLimiter:
    """Keeps requests under the provider's per-minute limit (Gemini free tier: 15/min), shared by every call in the process."""
    def __init__(self, rpm: int):
        self.rpm, self.times, self.lock = rpm, [], asyncio.Lock()

    async def wait(self):
        if self.rpm <= 0: return
        async with self.lock:
            while True:
                now = time.monotonic()
                self.times = [t for t in self.times if now - t < 60]
                if len(self.times) < self.rpm:
                    self.times.append(now); return
                await asyncio.sleep(60 - (now - self.times[0]) + 0.2)


_limiters: dict[str, RateLimiter] = {}


def limiter(name: str) -> RateLimiter:
    if name not in _limiters:
        default = "12" if name == "gemini" else "0"
        _limiters[name] = RateLimiter(int(os.getenv("BROFESSOR_RPM", default) or 0))
    return _limiters[name]


def _retry_after(r) -> float | None:
    """Seconds the API asks us to wait (Gemini: RetryInfo.retryDelay "37s"; OpenAI-style: Retry-After header)."""
    h = r.headers.get("retry-after")
    if h and h.replace(".", "", 1).isdigit(): return float(h)
    m = re.search(r'"retryDelay":\s*"([\d.]+)s"', r.text)
    return float(m.group(1)) if m else None


class ProviderError(RuntimeError):
    pass


Message = dict  # {"role": "user" | "assistant", "content": str}
Image = tuple[str, bytes]   # (mime type, bytes), attached to the last user message (vision calls, Phase 5)


class Provider:
    name = "base"

    def __init__(self, model: str):
        self.model = model

    async def complete(self, system: str, messages: list[Message], max_tokens: int = 4000, images: list[Image] | None = None,
                       thinking: str | None = None) -> Completion:
        raise NotImplementedError

    async def _post(self, url: str, headers: dict, body: dict) -> dict:
        last = None
        self.queued = 0.0
        async with httpx.AsyncClient(timeout=120) as client:
            for attempt in range(5):
                q0 = time.perf_counter()
                await limiter(self.name).wait()
                self.queued += time.perf_counter() - q0
                r = await client.post(url, headers=headers, json=body)
                if r.status_code == 200:
                    return r.json()
                last = f"{r.status_code}: {r.text[:400]}"
                if r.status_code == 429:
                    if "PerDay" in r.text or "per day" in r.text.lower():
                        raise ProviderError(f"{self.name}: daily free quota used up. It resets tomorrow (or add billing / another key).")
                    wait = _retry_after(r)
                    if wait is None or wait > 90: wait = 15 * (attempt + 1)
                    await asyncio.sleep(min(wait, 90) + 1); continue
                if r.status_code in (500, 502, 503, 504):
                    await asyncio.sleep(2 * (attempt + 1)); continue
                break
        if last and last.startswith("429"):
            raise ProviderError(f"{self.name}: rate limit still hit after retries. Wait a minute and try again, or lower BROFESSOR_RPM.")
        raise ProviderError(f"{self.name} API error {last}")


class OpenAICompatProvider(Provider):
    name = "openai"

    async def complete(self, system, messages, max_tokens=4000, images=None, thinking=None):
        key = os.getenv("OPENAI_API_KEY", "")
        base = config.OPENAI_BASE_URL.rstrip("/")
        if not key and "localhost" not in base: raise ProviderError("OPENAI_API_KEY is not set")
        t = time.perf_counter()
        msgs = [dict(m) for m in messages]
        if images:
            msgs[-1]["content"] = [{"type": "text", "text": msgs[-1]["content"]}] + [
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(b).decode()}"}} for mime, b in images]
        j = await self._post(f"{base}/chat/completions", {"Authorization": f"Bearer {key}", "content-type": "application/json"},
                             {"model": self.model, "max_tokens": max_tokens, "response_format": {"type": "json_object"},
                              "messages": [{"role": "system", "content": system}] + msgs})
        u = j.get("usage", {})
        return Completion(j["choices"][0]["message"]["content"] or "", u.get("prompt_tokens", 0), u.get("completion_tokens", 0), time.perf_counter() - t, self.queued)


class GeminiProvider(Provider):
    name = "gemini"

    async def complete(self, system, messages, max_tokens=4000, images=None, thinking=None):
        key = os.getenv("GEMINI_API_KEY")
        if not key: raise ProviderError("GEMINI_API_KEY is not set")
        t = time.perf_counter()
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages]
        for mime, b in images or []:
            contents[-1]["parts"].append({"inline_data": {"mime_type": mime, "data": base64.b64encode(b).decode()}})
        gen = {"responseMimeType": "application/json", "maxOutputTokens": max_tokens}
        # Gemini 3.x thinking levels (MINIMAL/LOW/MEDIUM/HIGH): more for the one call that must get the worked example right
        if thinking and self.model.startswith("gemini-3"):
            gen["thinkingConfig"] = {"thinkingLevel": thinking.upper()}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        hdr = {"x-goog-api-key": key, "content-type": "application/json"}
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "generationConfig": gen}
        try:
            j = await self._post(url, hdr, body)
        except ProviderError as e:
            if "thinkingConfig" not in gen or "400" not in str(e): raise
            gen.pop("thinkingConfig"); j = await self._post(url, hdr, body)      # model without thinking levels
        try:
            text = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError):
            raise ProviderError(f"gemini returned no text: {json.dumps(j)[:300]}")
        u = j.get("usageMetadata", {})
        return Completion(text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0), time.perf_counter() - t, self.queued)


class ReplayProvider(Provider):
    """Plays back recorded responses in order. Used by tests and for offline demos (no key)."""
    name = "replay"

    def __init__(self, model: str = "replay", responses: list[str] | None = None, file: str | None = None):
        super().__init__(model)
        if responses is None:
            data = json.loads(open(file or config.REPLAY_FILE, encoding="utf-8").read())
            responses = [r if isinstance(r, str) else json.dumps(r) for r in data["responses"]]
        self.responses = responses
        self.calls: list[tuple[str, list[Message]]] = []

    async def complete(self, system, messages, max_tokens=4000, images=None, thinking=None):
        if len(self.calls) >= len(self.responses):
            raise ProviderError("replay: ran out of recorded responses")
        self.calls.append((system, messages))
        text = self.responses[len(self.calls) - 1]
        delay = float(os.getenv("BROFESSOR_REPLAY_DELAY", "0.05"))   # simulate model latency in demos
        await asyncio.sleep(delay)
        return Completion(text, len(system) // 4 + sum(len(m["content"]) for m in messages) // 4, len(text) // 4, delay)


def make_provider(name: str | None = None, model: str | None = None) -> Provider:
    name = (name or config.PROVIDER).lower()
    model = model or (config.MODEL if name == config.PROVIDER else config.DEFAULT_MODELS.get(name, ""))
    return {"openai": OpenAICompatProvider, "gemini": GeminiProvider, "replay": ReplayProvider}[name](model)


def parse_json(text: str):
    """Models sometimes wrap JSON in prose or code fences; take the outermost object."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            return json.loads(t[a:b + 1])
        raise
