"""Spanish translation and disk caching for PDF vulnerability reports."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any, Final, Literal


if TYPE_CHECKING:
    from pathlib import Path


logger = logging.getLogger(__name__)

SupportedLanguage = Literal["en", "es"]

_CACHE_FILENAME: Final[str] = "report_translations_es.json"
_CACHE_LOCK = threading.Lock()

_OVERVIEW_KEYS: Final[tuple[str, ...]] = (
    "executive_summary",
    "methodology",
    "technical_analysis",
    "recommendations",
)

_VULN_PROSE_KEYS: Final[tuple[str, ...]] = (
    "title",
    "description",
    "impact",
    "technical_analysis",
    "poc_description",
    "remediation_steps",
    "assumptions",
)

_FIELD_SPLIT_RE: Final[re.Pattern[str]] = re.compile(
    r"^<<<FIELD:([a-z_]+)>>>[ \t]*\r?$",
    flags=re.MULTILINE,
)

_SYSTEM_PROMPT: Final[str] = (
    "You are a senior cybersecurity translator. Translate the text under each "
    "<<<FIELD:name>>> marker from English to Spanish. Keep every <<<FIELD:name>>> "
    "marker on its own line unchanged. Preserve all Markdown formatting, tables, "
    "inline code (`...`), fenced code blocks, URLs, file paths, HTTP headers and "
    "methods, parameter names, CVSS/CWE identifiers, and exploit payloads untouched. "
    "Output only the <<<FIELD:name>>> markers and their translated Spanish text."
)


def normalize_language(value: Any) -> SupportedLanguage:
    """Normalize a language code to ``'en'`` or ``'es'``."""
    raw = str(value or "").strip().lower()
    if raw in {"es", "es-es", "es-mx", "es-419", "spanish", "espanol", "español"}:
        return "es"
    return "en"


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def _cache_path(run_dir: Path) -> Path:
    return run_dir / ".state" / _CACHE_FILENAME


def _load_cache(run_dir: Path) -> dict[str, str]:
    path = _cache_path(run_dir)
    with _CACHE_LOCK:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(k): str(v)
        for k, v in data.items()
        if isinstance(k, str) and isinstance(v, str) and v.strip()
    }


def _save_cache(run_dir: Path, cache: dict[str, str]) -> None:
    path = _cache_path(run_dir)
    with _CACHE_LOCK:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(cache, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            logger.debug("Could not persist report translation cache at %s", path, exc_info=True)


def _coerce_prose(value: Any) -> str | None:
    if isinstance(value, list):
        joined = "\n".join(str(item) for item in value if str(item).strip())
        return joined.strip() or None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None


def _parse_marked_fields(text: str) -> dict[str, str]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        if len(lines) >= 2:
            body = "\n".join(lines[1:])
            if body.rstrip().endswith("```"):
                body = body.rstrip()[:-3]
            cleaned = body.strip()
    parts = _FIELD_SPLIT_RE.split(cleaned)
    parsed: dict[str, str] = {}
    for index in range(1, len(parts) - 1, 2):
        key = parts[index].strip()
        val = parts[index + 1].strip()
        if key and val:
            parsed[key] = val
    return parsed


def _extract_response_content(response: Any) -> str:
    try:
        content = response.choices[0].message.content or ""
    except (AttributeError, IndexError):
        return ""
    return content.strip() if isinstance(content, str) else ""


def _translate_bundle_via_llm(fields: dict[str, str]) -> dict[str, str]:
    """Translate a bundle of ``{field_name: english_text}`` to Spanish via the configured LLM."""
    if not fields:
        return {}

    from hexhound.config import load_settings

    llm = load_settings().llm
    if not llm.model or not (llm.api_key or llm.api_base):
        return {}

    import litellm

    litellm.drop_params = True
    litellm.suppress_debug_info = True
    if llm.extra_headers:
        existing: Any = litellm.headers
        current: dict[str, str] = (
            {str(k): str(v) for k, v in existing.items()} if isinstance(existing, dict) else {}
        )
        litellm.headers = {**current, **llm.extra_headers}  # type: ignore[assignment]

    prompt_blocks = [f"<<<FIELD:{key}>>>\n{value}" for key, value in fields.items()]
    kwargs: dict[str, Any] = {
        "model": llm.model,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(prompt_blocks)},
        ],
        "temperature": 0,
        "max_tokens": 8192,
        "timeout": 180,
    }
    if llm.api_base:
        kwargs["api_base"] = llm.api_base
    if llm.api_key:
        kwargs["api_key"] = llm.api_key

    response: Any = None
    try:
        response = litellm.completion(
            **kwargs,
            extra_body={"thinking": {"type": "disabled"}},
        )
    except Exception:
        try:
            response = litellm.completion(**kwargs)
        except Exception:
            logger.warning("LLM Spanish translation call failed", exc_info=True)

    content = _extract_response_content(response)
    if not content:
        return {}

    parsed = _parse_marked_fields(content)
    if not parsed and len(fields) == 1:
        only_key = next(iter(fields))
        return {only_key: content}
    return {k: v for k, v in parsed.items() if k in fields and v}


def _collect_missing_fields(
    mapping: dict[str, Any],
    keys: tuple[str, ...],
    cache: dict[str, str],
) -> dict[str, tuple[str, str]]:
    missing: dict[str, tuple[str, str]] = {}
    for key in keys:
        prose = _coerce_prose(mapping.get(key))
        if not prose:
            continue
        digest = _hash_text(prose)
        if digest not in cache:
            missing[key] = (digest, prose)
    return missing


def _apply_cached_fields(
    mapping: dict[str, Any],
    keys: tuple[str, ...],
    cache: dict[str, str],
) -> None:
    for key in keys:
        prose = _coerce_prose(mapping.get(key))
        if not prose:
            continue
        translated = cache.get(_hash_text(prose))
        if translated:
            mapping[key] = translated


def _run_translation_bundle(bundle: dict[str, tuple[str, str]]) -> dict[str, str]:
    source_map = {key: pair[1] for key, pair in bundle.items()}
    translated_map = _translate_bundle_via_llm(source_map)
    return {
        digest: translated
        for key, (digest, _) in bundle.items()
        if (translated := translated_map.get(key))
    }


def translate_run_for_report(
    run_dir: Path,
    record: dict[str, Any],
    vulns: list[dict[str, Any]],
    lang: SupportedLanguage = "en",
    *,
    use_llm: bool = True,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return ``(record, vulns)`` localized for ``lang`` (caching Spanish translations on disk)."""
    if lang != "es":
        return record, vulns

    record_copy = copy.deepcopy(record)
    vulns_copy = copy.deepcopy(vulns)
    cache = _load_cache(run_dir)

    pending_bundles: list[dict[str, tuple[str, str]]] = []
    scan_results = record_copy.get("scan_results")
    if isinstance(scan_results, dict):
        overview_missing = _collect_missing_fields(scan_results, _OVERVIEW_KEYS, cache)
        if overview_missing:
            pending_bundles.append(overview_missing)

    for vuln in vulns_copy:
        vuln_missing = _collect_missing_fields(vuln, _VULN_PROSE_KEYS, cache)
        if vuln_missing:
            pending_bundles.append(vuln_missing)

    if pending_bundles and use_llm:
        max_workers = min(6, len(pending_bundles))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for bundle_result in pool.map(_run_translation_bundle, pending_bundles):
                cache.update(bundle_result)
        _save_cache(run_dir, cache)

    if isinstance(scan_results, dict):
        _apply_cached_fields(scan_results, _OVERVIEW_KEYS, cache)

    for vuln in vulns_copy:
        _apply_cached_fields(vuln, _VULN_PROSE_KEYS, cache)

    return record_copy, vulns_copy


__all__ = [
    "SupportedLanguage",
    "normalize_language",
    "translate_run_for_report",
]
