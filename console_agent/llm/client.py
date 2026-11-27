import copy
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit

MAX_RESPONSE_BYTES = 2_000_000
REQUEST_TIMEOUT_SECONDS = 300


class LMStudio:
    max_output_tokens = 4096
    def __init__(self, model=None):
        self.last_usage = {}
        self.model = model or os.environ.get("LM_STUDIO_MODEL", "qwen/qwen3.5-9b")
        self.reasoning_effort = os.environ.get("LM_STUDIO_REASONING_EFFORT", "none")
        self.base = os.environ.get("LM_STUDIO_BASE_URL", "http://127.0.0.1:1234/v1").rstrip("/")
        if not self.model:
            raise ValueError("задайте LM_STUDIO_MODEL")
        address = urlsplit(self.base)
        if (address.scheme != "http" or address.hostname not in ("127.0.0.1", "localhost")
                or not address.port or address.username is not None
                or address.query or address.fragment):
            raise ValueError("LM_STUDIO_BASE_URL должен указывать на локальный сервер без учётных данных")

    def complete(self, messages, tools):
        self.last_usage = {}
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": self.max_output_tokens,
        }
        if tools:
            payload.update(tools=tools, tool_choice="auto")
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        request = urllib.request.Request(
            self.base + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise RuntimeError("Ответ LM Studio превышает допустимый размер")
                data = json.loads(raw)
        except urllib.error.HTTPError as error:
            error.close()

            raise RuntimeError(
                f"LM Studio HTTP {error.code}; проверьте загруженную модель и адрес сервера"
            ) from None
        except (urllib.error.URLError, TimeoutError):
            raise RuntimeError(
                "LM Studio недоступен; запустите локальный сервер и используйте resume"
            ) from None
        except (ValueError, UnicodeError):
            raise RuntimeError("LM Studio вернул некорректный JSON") from None
        usage = data.get("usage") if isinstance(data, dict) else None
        if isinstance(usage, dict):
            self.last_usage = {k: usage[k] for k in ("prompt_tokens", "completion_tokens")
                               if type(usage.get(k)) is int and usage[k] >= 0}
        message = self.validate_response(data)
        return {key: value for key, value in message.items()
                if key in ("role", "content", "tool_calls")}

    @staticmethod
    def validate_response(data):
        try:
            choice = data["choices"][0]
            message = choice["message"]
            finish_reason = choice["finish_reason"]

            if finish_reason not in ("stop", "tool_calls"):
                raise RuntimeError(f"Ответ модели не завершён: finish_reason={finish_reason}")
            if not isinstance(message, dict) or message.get("role") != "assistant":
                raise ValueError("ожидалось сообщение assistant")
            calls = message.get("tool_calls") or []
            if not isinstance(calls, list):
                raise ValueError("tool_calls должен быть списком")
            if finish_reason == "tool_calls" and not calls:
                raise ValueError("нет ожидаемых вызовов")
            content = message.get("content")
            if content is not None and not isinstance(content, str):
                raise ValueError("content должен быть строкой либо null")
            if not calls and (not isinstance(content, str) or not content.strip()):
                raise ValueError("пустой финальный ответ")
            seen_ids = set()
            for call in calls:
                if not isinstance(call, dict):
                    raise ValueError("tool call должен быть объектом")
                identifier = call.get("id")
                if not isinstance(identifier, str) or not identifier or identifier in seen_ids:
                    raise ValueError("неверный или повторяющийся id в ответе API")
                seen_ids.add(identifier)
                if call.get("type") != "function" or not isinstance(call.get("function"), dict):
                    raise ValueError("неверный формат tool call")

            # Сохраняем также служебные поля модели, нужные в следующих запросах.
            return copy.deepcopy(message)
        except (KeyError, IndexError, TypeError, ValueError):
            raise RuntimeError("Некорректный ответ LM Studio; выполнение остановлено") from None
