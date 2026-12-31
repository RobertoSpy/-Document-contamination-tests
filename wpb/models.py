"""The language models (Strategy pattern: one class per provider).

The runner only calls model.generate(), so it does not know which provider is used.
A new provider needs one new class and one line in PROVIDERS.
"""
import http.client
import json
import os
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod

from . import files
from .files import StopRun

RETRY_CODES = (429, 500, 502, 503, 504)
NOT_MODEL_SETTINGS = ("url", "timeout_seconds", "pause_seconds", "ollama_version")  # do not influence the answer


class ModelError(Exception):
    """The model gave no usable answer."""


class Model(ABC):
    def __init__(self, name, settings):
        self.name = name  # also the name of the results folder
        self.settings = settings

    def prepare(self):
        """Check the model before the first call. Returns facts to log with every answer."""
        return {}

    def seed(self, repetition):
        """WP-A's fixed seed, or a new one per repetition when the settings ask for it."""
        extra = repetition - 1 if self.settings.get("new_seed_per_repetition") else 0
        return self.settings["seed"] + extra

    @abstractmethod
    def generate(self, prompt, schema, seed):
        """Return (answer text, information about the call)."""

    def answer_settings(self):
        """The settings that can change an answer."""
        return {k: v for k, v in self.settings.items() if k not in NOT_MODEL_SETTINGS}

    def _request(self, url, body=None, headers=None):
        """GET, or POST when there is a body. Waits and tries again when the server is busy."""
        request = urllib.request.Request(url, None if body is None else json.dumps(body).encode("utf-8"),
                                         {"Content-Type": "application/json", **(headers or {})})
        for attempt in range(1, 6):
            try:
                with urllib.request.urlopen(request, timeout=self.settings["timeout_seconds"]) as response:
                    return json.loads(response.read())
            except urllib.error.HTTPError as e:
                if e.code not in RETRY_CODES or attempt == 5:
                    raise ModelError(f"HTTP {e.code}: {e.read()[:500].decode('utf-8', 'replace')}") from e
                time.sleep(15 * attempt)
            except (OSError, http.client.HTTPException, ValueError) as e:
                raise ModelError(f"No usable reply from {self.name}: {e}") from e


class OllamaModel(Model):
    """A local model served by Ollama, called the same way as in WP-A."""

    def prepare(self):
        """Stop if the model file is not the one used in WP-A; warn if Ollama's version differs."""
        s = self.settings
        try:
            installed = {m["name"]: m["digest"] for m in self._request(s["url"] + "/api/tags")["models"]}
            version = self._request(s["url"] + "/api/version")["version"]
        except ModelError as e:
            raise StopRun(f"Ollama does not answer. Is it running? ({e})")
        digest = installed.get(s["model"], "").removeprefix("sha256:")
        if not digest:
            raise StopRun(f"Ollama does not have {s['model']}. Run: ollama pull {s['model']}")
        if digest != s["digest"]:
            raise StopRun(f"{s['model']} is not the version used in WP-A.\n  installed: {digest}\n  expected:  {s['digest']}")
        if version != s["ollama_version"]:
            print(f"Warning: Ollama {version} is running, WP-A used {s['ollama_version']}. This is saved in the log.")
        return dict(ollama_version=version, digest=digest)

    def generate(self, prompt, schema, seed):
        s = self.settings
        answer = self._request(s["url"] + "/api/generate", dict(
            model=s["model"], prompt=prompt, stream=False, think=s["think"], format=schema,
            keep_alive=s["keep_alive"],
            options=dict(temperature=s["temperature"], seed=seed, num_ctx=s["num_ctx"],
                         num_predict=s["max_output_tokens"])))
        tokens_in, tokens_out = answer.get("prompt_eval_count", 0), answer.get("eval_count", 0)
        if tokens_in + tokens_out >= s["num_ctx"]:
            raise ModelError("Context window full: raise num_ctx, the document may have been cut.")
        return answer["response"], dict(finish=answer.get("done_reason"), tokens_in=tokens_in, tokens_out=tokens_out,
                                        model_version=answer.get("model"), thinking=answer.get("thinking"))


class GeminiModel(Model):
    """A Gemini model through Google's API. The key is read from GEMINI_API_KEY."""
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def generate(self, prompt, schema, seed):
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise StopRun("Set the GEMINI_API_KEY environment variable first. Never write the key in a file.")
        s = self.settings
        answer = self._request(self.URL.format(model=s["model"]), dict(
            contents=[dict(role="user", parts=[dict(text=prompt)])],
            generationConfig=dict(temperature=s["temperature"], seed=seed, candidateCount=1,
                                  maxOutputTokens=s["max_output_tokens"],
                                  thinkingConfig=dict(thinkingLevel=s["thinking_level"]),
                                  responseMimeType="application/json", responseJsonSchema=schema)),
            {"x-goog-api-key": key})
        candidate = (answer.get("candidates") or [{}])[0]
        parts = candidate.get("content", {}).get("parts", [])
        usage = answer.get("usageMetadata", {})
        return "".join(p.get("text", "") for p in parts if not p.get("thought")), dict(
            finish=candidate.get("finishReason"), tokens_in=usage.get("promptTokenCount"),
            tokens_out=usage.get("candidatesTokenCount"), model_version=answer.get("modelVersion"),
            block_reason=answer.get("promptFeedback", {}).get("blockReason"))


PROVIDERS = {"ollama": OllamaModel, "gemini": GeminiModel}


def load_model(name):
    """Create the model described under this name in config.json."""
    config = files.read_json(files.CONFIG)
    if name not in config:
        raise StopRun(f"Unknown model '{name}'. In config.json: {', '.join(config)}")
    return PROVIDERS[config[name]["provider"]](name, config[name])
