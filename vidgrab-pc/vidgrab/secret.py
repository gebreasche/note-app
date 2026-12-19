"""Keeps a password so that only this Windows user can read it back (DPAPI). Elsewhere it is only obscured."""
import base64
import os


def _dpapi(data, protect):
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    inb = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inb), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def seal(text):
    raw = text.encode("utf-8")
    if os.name == "nt":
        try:
            return "dpapi:" + base64.b64encode(_dpapi(raw, True)).decode()
        except Exception:  # noqa: BLE001
            pass
    return "b64:" + base64.b64encode(raw).decode()


def unseal(value):
    try:
        kind, _, body = (value or "").partition(":")
        raw = base64.b64decode(body)
        if kind == "dpapi":
            raw = _dpapi(raw, False)
        elif kind != "b64":
            return ""
        return raw.decode("utf-8")
    except Exception:  # noqa: BLE001
        return ""
