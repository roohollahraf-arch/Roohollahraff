# -*- coding: utf-8 -*-
"""
رصد عبری · ایکس و یوتیوب — نسخهٔ دسکتاپ ویندوز (HebrewOsintMonitor)

پوستهٔ بومی ویندوز با pywebview (موتور Edge WebView2) روی همان رابط کاربری
تک‌فایلی hebrew-osint-desktop.html. برنامه رایگان و مستقل است و همهٔ داده‌ها را
روی همین رایانه نگه می‌دارد.

پل JavaScript (window.pywebview.api):
  - load_bookmarks()                 خواندن نشان‌شده‌ها از %APPDATA%\\HebrewOsintMonitor\\bookmarks.json
  - save_bookmarks(json_string)      ذخیرهٔ اتمی نشان‌شده‌ها در همان فایل
  - open_external(url)               باز کردن لینک‌های http/https در مرورگر پیش‌فرض
  - save_export(filename, content)   ذخیرهٔ خروجی JSON در Documents
  - app_info()                       اطلاعات نسخه و مسیرها برای بخش «درباره»
"""
from __future__ import annotations

import json
import os
import sys
import webbrowser
from pathlib import Path

APP_NAME = "HebrewOsintMonitor"
APP_TITLE = "رصد عبری · ایکس و یوتیوب"
APP_VERSION = "1.0.0"
WIN_W, WIN_H = 1280, 820
MIN_W, MIN_H = 900, 600
BG_COLOR = "#0b1020"


def resource_path(rel: str) -> Path:
    """Resolve a bundled resource both in development and inside PyInstaller --onefile."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / rel
    return Path(__file__).resolve().parent / rel


def app_data_dir() -> Path:
    """%APPDATA%\\HebrewOsintMonitor on Windows, with sane fallbacks elsewhere."""
    root = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
    if root:
        d = Path(root) / APP_NAME
    else:
        d = Path.home() / f".{APP_NAME.lower()}"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return d


DATA_DIR = app_data_dir()
BOOKMARKS_FILE = DATA_DIR / "bookmarks.json"
WEBVIEW_STORAGE_DIR = DATA_DIR / "webview"
UI_FILE = resource_path("ui") / "hebrew-osint-desktop.html"


def _show_message(title: str, text: str, error: bool = True) -> None:
    """Native Windows message box when available; never raise."""
    printed = False
    try:
        print(f"[{title}] {text}")
        printed = True
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import ctypes
            flags = 0x10 if error else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
            ctypes.windll.user32.MessageBoxW(0, text, title, flags)
            return
        except Exception:
            pass
    if not printed:
        pass


def _webview2_runtime_present() -> bool:
    """Return True if Microsoft Edge WebView2 Runtime looks installed (Windows only)."""
    if sys.platform != "win32":
        return True
    try:
        import winreg

        guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        candidates = [
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}", "pv"),
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}", "pv"),
            (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}", "pv"),
        ]
        for root, path, value_name in candidates:
            try:
                with winreg.OpenKey(root, path) as key:
                    pv, _ = winreg.QueryValueEx(key, value_name)
                    if str(pv).strip() and str(pv).strip() != "0.0.0.0":
                        return True
            except OSError:
                continue
        known_dirs = [
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "EdgeWebView" / "Application",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft" / "EdgeWebView" / "Application",
        ]
        for d in known_dirs:
            try:
                if d.is_dir() and any(d.iterdir()):
                    return True
            except Exception:
                continue
        return False
    except Exception:
        # If detection itself fails, let pywebview try rather than blocking the user.
        return True


def _open_ui_in_browser() -> bool:
    """Fallback: open the bundled standalone HTML in the default browser (Edge/Chrome)."""
    try:
        if UI_FILE.exists():
            webbrowser.open(UI_FILE.as_uri())
            return True
    except Exception:
        pass
    return False


class Api:
    """Small bridge between the HTML UI and the Windows shell."""

    def __init__(self) -> None:
        self._window = None

    # Private: pywebview exposes only public methods to JavaScript.
    def _bind_window(self, window) -> None:
        self._window = window

    # ---------- bookmarks ----------
    def load_bookmarks(self) -> str:
        try:
            if BOOKMARKS_FILE.exists():
                raw = BOOKMARKS_FILE.read_text(encoding="utf-8")
                json.loads(raw)  # validate; fall through to [] on corruption
                return raw
        except Exception as exc:
            print("[bookmarks] load failed:", exc)
        return "[]"

    def save_bookmarks(self, payload) -> dict:
        try:
            if not isinstance(payload, str):
                payload = json.dumps(payload, ensure_ascii=False)
            data = json.loads(payload)
            if not isinstance(data, list):
                return {"ok": False, "error": "bookmarks payload must be a JSON list"}
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            tmp = BOOKMARKS_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, BOOKMARKS_FILE)
            return {"ok": True, "count": len(data), "path": str(BOOKMARKS_FILE)}
        except Exception as exc:
            print("[bookmarks] save failed:", exc)
            return {"ok": False, "error": str(exc)}

    # ---------- external links ----------
    def open_external(self, url) -> dict:
        try:
            u = str(url or "").strip()
            low = u.lower()
            if low.startswith("http://") or low.startswith("https://") or low.startswith("mailto:"):
                webbrowser.open(u)
                return {"ok": True}
            return {"ok": False, "error": "only http(s)/mailto links are opened"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ---------- JSON export ----------
    def save_export(self, filename, content) -> dict:
        try:
            safe = "".join(ch for ch in str(filename or "export.json") if ch.isalnum() or ch in "._-")
            if not safe or safe in (".", ".."):
                safe = "hebrew-osint-bookmarks.json"
            if not safe.lower().endswith(".json"):
                safe += ".json"
            out_dir = Path.home() / "Documents"
            if not out_dir.is_dir():
                out_dir = DATA_DIR
            out = out_dir / safe
            out.write_text(str(content or ""), encoding="utf-8")
            return {"ok": True, "path": str(out)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ---------- about ----------
    def app_info(self) -> dict:
        return {
            "name": APP_NAME,
            "title": APP_TITLE,
            "version": APP_VERSION,
            "bookmarks_path": str(BOOKMARKS_FILE),
            "data_dir": str(DATA_DIR),
            "platform": sys.platform,
            "frozen": bool(getattr(sys, "frozen", False)),
        }


def _prepare_windows_process() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on HiDPI screens
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)
        except Exception:
            pass
    except Exception:
        pass


def _missing_webview2_fallback(detail: str = "") -> int:
    msg = (
        "موتور Microsoft Edge WebView2 روی این سیستم پیدا نشد.\n\n"
        "راه‌حل ۱ (توصیه‌شده): «Microsoft Edge WebView2 Runtime» را از نشانی زیر نصب کنید و دوباره برنامه را باز کنید:\n"
        "https://developer.microsoft.com/microsoft-edge/webview2/\n\n"
        "راه‌حل ۲: همین حالا نسخهٔ مرورگری برنامه (فایل ui/hebrew-osint-desktop.html) در مرورگر پیش‌فرض شما باز می‌شود؛ "
        "با Chrome یا Microsoft Edge کار می‌کند و همهٔ امکانات را دارد.\n\n"
        "رصد عبری · ایکس و یوتیوب — رایگان و مستقل"
    )
    if detail:
        msg += f"\n\nجزئیات فنی: {detail}"
    _show_message(APP_TITLE, msg, error=True)
    _open_ui_in_browser()
    return 1


def main() -> int:
    _prepare_windows_process()

    if not UI_FILE.exists():
        _show_message(
            APP_TITLE,
            f"فایل رابط کاربری پیدا نشد:\n{UI_FILE}\n\nبستهٔ برنامه را دوباره از Artifact گیت‌هاب دریافت کنید.",
            error=True,
        )
        return 2

    if not _webview2_runtime_present():
        return _missing_webview2_fallback("WebView2 Runtime در رجیستری ویندوز یافت نشد")

    try:
        import webview
    except Exception as exc:  # pragma: no cover - only on broken installs
        return _missing_webview2_fallback(f"import webview failed: {exc}")

    api = Api()
    try:
        window = webview.create_window(
            APP_TITLE,
            url=UI_FILE.as_uri(),
            js_api=api,
            width=WIN_W,
            height=WIN_H,
            min_size=(MIN_W, MIN_H),
            background_color=BG_COLOR,
            text_select=True,
            confirm_close=False,
        )
    except Exception as exc:
        return _missing_webview2_fallback(f"create_window failed: {exc}")

    try:
        api._bind_window(window)
    except Exception:
        pass

    debug = bool(os.environ.get("HEBREW_OSINT_DEBUG"))
    start_kwargs = {"private_mode": False, "debug": debug}
    try:
        WEBVIEW_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        start_kwargs["storage_path"] = str(WEBVIEW_STORAGE_DIR)
    except Exception:
        pass
    if sys.platform == "win32":
        # Edge WebView2 (Chromium) is the default on Windows; be explicit.
        start_kwargs["gui"] = "edgechromium"

    try:
        webview.start(**start_kwargs)
    except TypeError:
        # Older pywebview builds may not accept some start() kwargs.
        try:
            webview.start(private_mode=False, debug=debug)
        except Exception as exc:
            return _missing_webview2_fallback(f"webview.start failed: {exc}")
    except Exception as exc:
        return _missing_webview2_fallback(f"webview.start failed: {exc}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
