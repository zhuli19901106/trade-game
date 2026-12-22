"""Local secret protection for AI model API keys.

On Windows the key is encrypted with the current user's DPAPI credentials
(CryptProtectData) and stored as ``dpapi:<base64>``. Other platforms / failure
fall back to ``plain:<base64>``; the key is never written to diagnostics,
backups or logs, and API responses only expose a short mask/hint.
"""

from __future__ import annotations

import base64
import ctypes
import os
import sys
from ctypes import wintypes

PREFIX_DPAPI = "dpapi:"
PREFIX_PLAIN = "plain:"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _make_blob(data: bytes):
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    return blob, buffer


def _windows_api():
    if sys.platform != "win32":
        return None
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return crypt32, kernel32


def protect_secret(text: str) -> str:
    """Encrypt a secret for local storage. Empty string stays empty."""
    value = str(text or "")
    if not value:
        return ""
    api = _windows_api()
    if api is not None:
        crypt32, kernel32 = api
        in_blob, _buffer = _make_blob(value.encode("utf-8"))
        out_blob = _DataBlob()
        try:
            ok = crypt32.CryptProtectData(
                ctypes.byref(in_blob),
                "TradeGameAI",
                None,
                None,
                None,
                0,
                ctypes.byref(out_blob),
            )
            if ok:
                data = ctypes.string_at(out_blob.pbData, out_blob.cbData)
                return PREFIX_DPAPI + base64.b64encode(data).decode("ascii")
        except Exception:  # noqa: BLE001 - fall through to plain local storage
            pass
        finally:
            if out_blob.pbData:
                kernel32.LocalFree(out_blob.pbData)
    return PREFIX_PLAIN + base64.b64encode(value.encode("utf-8")).decode("ascii")


def unprotect_secret(token: str) -> str:
    """Decrypt a stored secret. Returns empty string when unreadable."""
    raw = str(token or "")
    if not raw:
        return ""
    try:
        if raw.startswith(PREFIX_DPAPI):
            api = _windows_api()
            if api is None:
                return ""
            crypt32, kernel32 = api
            in_blob, _buffer = _make_blob(base64.b64decode(raw[len(PREFIX_DPAPI) :]))
            out_blob = _DataBlob()
            desc = wintypes.LPWSTR()
            ok = crypt32.CryptUnprotectData(
                ctypes.byref(in_blob),
                ctypes.byref(desc),
                None,
                None,
                None,
                0,
                ctypes.byref(out_blob),
            )
            if not ok:
                return ""
            try:
                return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode("utf-8")
            finally:
                if out_blob.pbData:
                    kernel32.LocalFree(out_blob.pbData)
                if desc:
                    kernel32.LocalFree(ctypes.cast(desc, ctypes.c_void_p))
        if raw.startswith(PREFIX_PLAIN):
            return base64.b64decode(raw[len(PREFIX_PLAIN) :]).decode("utf-8")
    except Exception:  # noqa: BLE001 - corrupt token should not crash startup
        return ""
    return ""


def mask_secret(secret: str) -> str | None:
    """Return a short non-reversible hint (last 4 chars) or None."""
    value = str(secret or "").strip()
    if not value:
        return None
    if len(value) <= 4:
        return "••••"
    return f"••••{value[-4:]}"
