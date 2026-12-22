"""SYNOPSIS: API request and result models.
DESCRIPTION: Validate collection templates and resolve environment variables.
EXAMPLE: RequestSpec(name="Get users", url="{{baseUrl}}/users")
NOTES: Secrets may be referenced from process environment variables.
"""
import copy
import json
import os
import re
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional

VAR = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")
TOKEN = re.compile(r"^[!#$%&'*+.^_\x60|~0-9A-Za-z-]+$")


class APIError(RuntimeError):
    """An expected, sanitized API workspace error."""


@dataclass
class RequestSpec:
    name: str = "Untitled request"
    method: str = "GET"
    url: str = ""
    headers: Dict[str, str] = field(default_factory=dict)
    params: List[List[str]] = field(default_factory=list)
    body: dict = field(default_factory=lambda: {"type": "none"})
    auth: dict = field(default_factory=lambda: {"type": "none"})
    checks: List[dict] = field(default_factory=list)
    captures: List[dict] = field(default_factory=list)
    timeout: float = 30.0
    max_bytes: int = 5 * 1024 * 1024
    follow_redirects: bool = False

    @classmethod
    def load(cls, value):
        if not isinstance(value, dict):
            raise APIError("Request must be a JSON object.")
        try:
            spec = cls(**copy.deepcopy(value))
        except TypeError as exc:
            raise APIError("Request has unknown or invalid fields.") from exc
        if not isinstance(spec.name, str) or not spec.name.strip():
            raise APIError("Request name must be text.")
        if not isinstance(spec.url, str) or not isinstance(spec.method, str):
            raise APIError("URL and method must be strings.")
        if not isinstance(spec.headers, dict) or not all(isinstance(k, str) and isinstance(v, str) for k,v in spec.headers.items()):
            raise APIError("Headers must be an object of string names and values.")
        if not isinstance(spec.params, list) or not all(isinstance(x, (list, tuple)) and len(x) == 2 and all(isinstance(y, str) for y in x) for x in spec.params):
            raise APIError("Parameters must be pairs of strings.")
        if not isinstance(spec.body, dict) or not isinstance(spec.auth, dict):
            raise APIError("Body and authentication must be objects.")
        if not isinstance(spec.checks, list) or not all(isinstance(c, dict) for c in spec.checks):
            raise APIError("Checks must be a list of objects.")
        if not isinstance(spec.captures,list) or not all(isinstance(c,dict) for c in spec.captures):
            raise APIError("Captures must be a list of objects.")
        if isinstance(spec.timeout, bool) or not isinstance(spec.timeout, (int,float)) or not 0.1 <= spec.timeout <= 600:
            raise APIError("Timeout must be between 0.1 and 600 seconds.")
        if isinstance(spec.max_bytes, bool) or not isinstance(spec.max_bytes, int) or not 1 <= spec.max_bytes <= 50 * 1024 * 1024:
            raise APIError("Response limit must be between 1 and 52428800 bytes.")
        if not isinstance(spec.follow_redirects, bool):
            raise APIError("follow_redirects must be true or false.")
        return spec

    def resolved(self, values=None):
        values = values or {}
        def replace(value):
            if isinstance(value, str):
                def sub(match):
                    key = match.group(1)
                    result = values.get(key, os.environ.get(key))
                    if result is None:
                        raise APIError("Missing variable: " + key)
                    return str(result)
                # Single-pass replacement prevents unexpected recursive expansion.
                return VAR.sub(sub, value)
            if isinstance(value, list):
                return [replace(v) for v in value]
            if isinstance(value, dict):
                return {k:replace(v) for k,v in value.items()}
            return value
        return RequestSpec.load(replace(asdict(self)))


@dataclass
class Response:
    status: int
    reason: str
    headers: List[List[str]]
    body: bytes
    elapsed_ms: float
    truncated: bool = False
    redirects: int = 0
    captured_bytes: Optional[int] = None

    @property
    def size(self):
        return len(self.body) if self.captured_bytes is None else self.captured_bytes

    def header(self, name):
        values = [v for k,v in self.headers if k.lower() == name.lower()]
        return ", ".join(values)

    def text(self):
        encoding = self.header("Content-Encoding").lower()
        if encoding not in ("", "identity"):
            raise APIError("Response uses content encoding " + encoding + "; export raw bytes.")
        content_type = self.header("Content-Type").lower()
        media = content_type.split(";",1)[0].strip()
        if media and not (media.startswith("text/") or any(x in media for x in ("json", "xml", "javascript", "x-www-form-urlencoded", "graphql"))):
            raise APIError("Binary response; export raw bytes.")
        if b"\0" in self.body:
            raise APIError("Binary response; export raw bytes.")
        match = re.search(r'charset\s*=\s*["\']?([^;\s"\']+)', content_type)
        charset = match.group(1) if match else "utf-8"
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")

    def pretty(self):
        try:
            text = self.text()
        except APIError as exc:
            return "[" + str(exc) + "]"
        if not self.truncated:
            try:
                return json.dumps(json.loads(text), indent=2, ensure_ascii=False)
            except (ValueError, RecursionError):
                pass
        return text


@dataclass
class CheckResult:
    description: str
    passed: bool
    detail: str


@dataclass
class RunResult:
    name: str
    method: str
    origin: str = ""
    response: Optional[Response] = None
    checks: List[CheckResult] = field(default_factory=list)
    error: str = ""
    iteration: int = 1

    @property
    def passed(self):
        if self.error or self.response is None:
            return False
        if self.checks:
            # A 4xx/5xx is valid if explicit status expectation passed.
            has_status = any(c.description.startswith("Status ") for c in self.checks)
            return all(c.passed for c in self.checks) and (has_status or self.response.status < 400)
        return self.response.status < 400

    def summary(self):
        r = self.response
        return {"name":self.name, "method":self.method, "origin":self.origin,
                "iteration":self.iteration, "passed":self.passed, "status":r.status if r else None,
                "elapsed_ms":round(r.elapsed_ms,2) if r else None,
                "bytes":r.size if r else 0, "truncated":r.truncated if r else False,
                "checks":[asdict(c) for c in self.checks], "error":self.error}
