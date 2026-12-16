"""Persist the last API settings locally; protect API keys with Windows DPAPI."""
import base64
import ctypes
import json
import os
from pathlib import Path

from api_config import APIConfig, SearchConfig


CONFIG_PATH = Path(__file__).resolve().with_name("config.local.json")
SCHEMA_VERSION = 1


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
        len(data),
        ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_byte)),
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
    encrypted = base64.b64decode(value, validate=True)
    return _dpapi(encrypted, protect=False).decode("utf-8")


def save_config(config, path=CONFIG_PATH):
    """Save non-secret settings and DPAPI-protected API keys."""
    config.validate()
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
            "endpoint": config.search.endpoint,
            "api_key_dpapi": _protect_secret(config.search.api_key),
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


def load_config(path=CONFIG_PATH):
    """Load the last saved settings, or return defaults when no file exists."""
    path = Path(path)
    if not path.exists():
        return APIConfig()

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("本地 API 配置文件无法读取或格式已损坏") from exc

    if not isinstance(payload, dict) or payload.get("version") != SCHEMA_VERSION:
        raise ValueError("本地 API 配置文件版本不受支持")

    model = payload.get("model") or {}
    search = payload.get("search") or {}
    config = APIConfig(
        protocol=model.get("protocol", APIConfig().protocol),
        endpoint=model.get("endpoint", APIConfig().endpoint),
        model=model.get("model", APIConfig().model),
        api_key=_unprotect_secret(model.get("api_key_dpapi", "")),
        search=SearchConfig(
            protocol=search.get("protocol", SearchConfig().protocol),
            endpoint=search.get("endpoint", SearchConfig().endpoint),
            api_key=_unprotect_secret(search.get("api_key_dpapi", "")),
        ),
    )
    return config.validate()
