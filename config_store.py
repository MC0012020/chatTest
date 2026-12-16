"""Persist all API provider profiles locally; protect credentials with Windows DPAPI."""
import base64
import ctypes
import json
import os
from pathlib import Path

from api_config import (
    APIConfig, SearchConfig, MODEL_PRESETS, SEARCH_PRESETS,
    SEARCH_DEEPSEEK_NATIVE,
)


CONFIG_PATH = Path(__file__).resolve().with_name("config.local.json")
SCHEMA_VERSION = 2
SUPPORTED_SCHEMA_VERSIONS = (1, SCHEMA_VERSION)


def _dpapi(data, protect):
    """Encrypt/decrypt bytes for the current Windows user."""
    if os.name != "nt":
        raise RuntimeError("API Key 安全保存目前仅支持 Windows（DPAPI）")

    from ctypes import wintypes

    class DataBlob(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_byte)),
        ]

    input_buffer = ctypes.create_string_buffer(data, len(data))
    input_blob = DataBlob(
        len(data), ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_byte))
    )
    output_blob = DataBlob()

    crypt32 = ctypes.WinDLL("Crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("Kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    if protect:
        function = crypt32.CryptProtectData
        function.argtypes = [
            ctypes.POINTER(DataBlob), wintypes.LPCWSTR,
            ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(DataBlob),
        ]
        function.restype = wintypes.BOOL
        ok = function(
            ctypes.byref(input_blob), "chatTest API config",
            None, None, None, 0x1, ctypes.byref(output_blob),
        )
    else:
        function = crypt32.CryptUnprotectData
        function.argtypes = [
            ctypes.POINTER(DataBlob), ctypes.c_void_p,
            ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(DataBlob),
        ]
        function.restype = wintypes.BOOL
        ok = function(
            ctypes.byref(input_blob), None,
            None, None, None, 0x1, ctypes.byref(output_blob),
        )

    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        if output_blob.pbData:
            kernel32.LocalFree(ctypes.cast(output_blob.pbData, ctypes.c_void_p))


def _protect_secret(value):
    if not value:
        return ""
    encrypted = _dpapi(value.encode("utf-8"), protect=True)
    return base64.b64encode(encrypted).decode("ascii")


def _unprotect_secret(value):
    if not value:
        return ""
    if not isinstance(value, str):
        raise ValueError("本地 API Key 配置格式无效")
    try:
        encrypted = base64.b64decode(value, validate=True)
        return _dpapi(encrypted, protect=False).decode("utf-8")
    except (ValueError, TypeError, UnicodeError) as exc:
        raise ValueError("本地 API Key 无法解密，请检查配置文件") from exc


def _model_profile_payload(profile):
    return {
        "endpoint": profile.get("endpoint", ""),
        "model": profile.get("model", ""),
        "api_key_dpapi": _protect_secret(profile.get("api_key", "")),
    }


def _search_profile_payload(profile):
    return {
        "endpoint": profile.get("endpoint", ""),
        "api_key_dpapi": _protect_secret(profile.get("api_key", "")),
    }


def save_config(config, path=CONFIG_PATH):
    """Save active settings and every provider profile in one atomic write."""
    config.validate()

    model_profiles = {
        name: dict(profile) for name, profile in config.model_profiles.items()
    }
    model_profiles[config.protocol] = {
        "endpoint": config.endpoint,
        "model": config.model,
        "api_key": config.api_key,
    }

    search_profiles = {
        name: dict(profile) for name, profile in config.search_profiles.items()
    }
    search_profiles[config.search.protocol] = {
        "endpoint": ("" if config.search.protocol == SEARCH_DEEPSEEK_NATIVE
                     else config.search.endpoint),
        "api_key": config.search.api_key,
    }

    payload = {
        "version": SCHEMA_VERSION,
        "model": {
            "protocol": config.protocol,
            "endpoint": config.endpoint,
            "model": config.model,
            "api_key_dpapi": _protect_secret(config.api_key),
        },
        "search": {
            "protocol": config.search.protocol,
            "endpoint": ("" if config.search.protocol == SEARCH_DEEPSEEK_NATIVE
                         else config.search.endpoint),
            "api_key_dpapi": _protect_secret(config.search.api_key),
        },
        "profiles": {
            "models": {
                name: _model_profile_payload(profile)
                for name, profile in model_profiles.items()
            },
            "search": {
                name: _search_profile_payload(profile)
                for name, profile in search_profiles.items()
            },
        },
    }

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _load_profiles(payload, active_model, active_search):
    profiles = payload.get("profiles", {})
    if not isinstance(profiles, dict):
        raise ValueError("本地 API 配置档案格式无效")

    raw_models = profiles.get("models", {})
    raw_search = profiles.get("search", {})
    if not isinstance(raw_models, dict) or not isinstance(raw_search, dict):
        raise ValueError("本地 API 配置档案格式无效")

    model_profiles = {}
    for provider, item in raw_models.items():
        if provider not in MODEL_PRESETS or not isinstance(item, dict):
            raise ValueError("本地主模型配置档案无效")
        model_profiles[provider] = {
            "endpoint": item.get("endpoint", MODEL_PRESETS[provider][0]),
            "model": item.get("model", MODEL_PRESETS[provider][1]),
            "api_key": _unprotect_secret(item.get("api_key_dpapi", "")),
        }

    search_profiles = {}
    for provider, item in raw_search.items():
        if provider not in SEARCH_PRESETS or not isinstance(item, dict):
            raise ValueError("本地搜索配置档案无效")
        search_profiles[provider] = {
            "endpoint": item.get("endpoint", SEARCH_PRESETS[provider]),
            "api_key": _unprotect_secret(item.get("api_key_dpapi", "")),
        }

    # Version 1 files contain only the active provider. Preserve it as a profile.
    model_profiles[active_model["protocol"]] = {
        "endpoint": active_model["endpoint"],
        "model": active_model["model"],
        "api_key": active_model["api_key"],
    }
    search_profiles[active_search["protocol"]] = {
        "endpoint": ("" if active_search["protocol"] == SEARCH_DEEPSEEK_NATIVE
                     else active_search["endpoint"]),
        "api_key": active_search["api_key"],
    }
    return model_profiles, search_profiles


def load_config(path=CONFIG_PATH):
    """Load saved settings, including all provider profiles; migrate schema v1."""
    path = Path(path)
    if not path.exists():
        return APIConfig()

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("本地 API 配置文件无法读取或格式已损坏") from exc

    if (not isinstance(payload, dict)
            or payload.get("version") not in SUPPORTED_SCHEMA_VERSIONS):
        raise ValueError("本地 API 配置文件版本不受支持")

    model = payload.get("model") or {}
    search = payload.get("search") or {}
    if not isinstance(model, dict) or not isinstance(search, dict):
        raise ValueError("本地 API 配置文件格式无效")
    active_model = {
        "protocol": model.get("protocol", APIConfig().protocol),
        "endpoint": model.get("endpoint", APIConfig().endpoint),
        "model": model.get("model", APIConfig().model),
        "api_key": _unprotect_secret(model.get("api_key_dpapi", "")),
    }
    active_search = {
        "protocol": search.get("protocol", SearchConfig().protocol),
        "endpoint": search.get("endpoint", SearchConfig().endpoint),
        "api_key": _unprotect_secret(search.get("api_key_dpapi", "")),
    }
    if not all(isinstance(value, str) for value in active_model.values()):
        raise ValueError("本地主模型配置字段无效")
    if not all(isinstance(value, str) for value in active_search.values()):
        raise ValueError("本地搜索配置字段无效")
    model_profiles, search_profiles = _load_profiles(
        payload, active_model, active_search
    )

    config = APIConfig(
        protocol=active_model["protocol"],
        endpoint=active_model["endpoint"],
        model=active_model["model"],
        api_key=active_model["api_key"],
        search=SearchConfig(
            protocol=active_search["protocol"],
            endpoint=active_search["endpoint"],
            api_key=active_search["api_key"],
        ),
        model_profiles=model_profiles,
        search_profiles=search_profiles,
    )
    return config.validate()
