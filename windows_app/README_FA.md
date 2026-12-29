# رصد عبری · ایکس و یوتیوب — نسخهٔ دسکتاپ ویندوز

اپ رایگان و مستقلِ رصد شبانه‌روزی ویدئوهای عبری‌زبان **ایکس و یوتیوب** با ترجمهٔ فارسی، برای ویندوز.
دو شکلِ آماده دارد:

| | فایل | نیاز به نصب | نیاز به گیت‌هاب Actions |
|---|---|---|---|
| ۱) **نسخهٔ فوری (تک‌فایل HTML)** | `ui/hebrew-osint-desktop.html` (و `/workspace/hebrew-osint-desktop.html`) | هیچ — فقط دوبار کلیک روی فایل با Chrome یا Microsoft Edge | ❌ ندارد |
| ۲) **نسخهٔ بومی EXE** | `HebrewOsintMonitor.exe` (با GitHub Actions ساخته می‌شود) | Microsoft Edge WebView2 (در ویندوز ۱۰/۱۱ معمولاً از قبل نصب است) | ✅ یک‌بار افزودن workflow |

هر دو نسخه **دقیقاً همان رابط کاربری فارسی و راست‌به‌چپ** را دارند و داده را به‌صورت زنده از مخزن
`roohollahraf-arch/Roohollahraff` (فایل‌های `data/feed.json`، `data/stats.json`،
`app/app/src/main/assets/sources_x.json` و `sources_youtube.json`) می‌خوانند.

---

## ۱) اجرای فوری (بدون هیچ تنظیمی)

1. فایل **`hebrew-osint-desktop.html`** را دانلود کنید (ضمیمهٔ گفت‌وگو، یا پوشهٔ گوگل‌درایو «رصد عبری - ایکس و یوتیوب»).
2. روی آن **دوبار کلیک** کنید تا در Chrome یا Microsoft Edge باز شود (یا Open with → Edge/Chrome).
3. همین! داشبورد با دادهٔ زنده از GitHub پر می‌شود:
   - **داشبورد**: ۸ کارت آمار (کل ویدئوها، فوری 🔴، مهم 🟠، تکمیلی ⚪، یوتیوب، ایکس، ۲۴ ساعت اخیر، وضعیت twikit)، تفکیک ۷ محور (کلیک‌پذیر) و آخرین ۶ مورد فوری.
   - **فید اخبار**: جست‌وجوی فوری (فارسی + عبری)، فیلتر منبع/اولویت/محور، متن اصلی عبری، نکتهٔ خبری، وضعیت ادعا/بررسی، نشانک ★ و کپی لینک.
   - **ویدئوها**: گرید ۲–۳ ستونی با تصویر بندانگشتی یوتیوب/ایکس و کارت جایگزین برای ایکس.
   - **نشان‌شده‌ها**: ذخیره در `localStorage` مرورگر + خروجی/ورود JSON و پاک‌کردن.
   - **منابع و تنظیمات**: شناسهٔ مخزن GitHub، فاصلهٔ به‌روزرسانی خودکار (۵/۱۰/۳۰ دقیقه/خاموش)، هشدار موارد 🔴 جدید، فهرست جست‌وجوپذیر **۱۶۳ حساب واقعی ایکس (۵۷ اولویت ۱ + ۱۰۶ اولویت ۲)** و **۲۷ کانال تأییدشدهٔ یوتیوب** و لینک صفحهٔ GitHub Actions.

> **اینترنت لازم است** تا فید زنده از GitHub خوانده شود (هدرهای CORS گیت‌هاب `Access-Control-Allow-Origin: *` است و روی `file://` هم کار می‌کند).
> پس از هر بار دریافت موفق، آخرین داده در مرورگر کش می‌شود تا در قطعی اینترنت هم قابل مطالعه باشد.
> اگر فونت Vazirmatn در دسترس نباشد، به‌طور خودکار به Tahoma/Segoe UI برمی‌گردد.

---

## ۲) ساخت EXE ویندوزی با GitHub Actions (یک‌بار)

فایل workflow آماده در **`windows_app/build-windows.yml`** است.

1. در GitHub مخزن `roohollahraf-arch/Roohollahraff` → دکمهٔ **Add file → Create new file**.
2. مسیر را دقیقاً بنویسید: **`.github/workflows/build-windows.yml`**
3. محتوای `windows_app/build-windows.yml` را کامل کپی و پیست کنید → **Commit changes**.
4. به تب **Actions** بروید → گردش‌کار **Build Windows EXE (HebrewOsintMonitor)** → **Run workflow** → Run.
5. حدود ۲–۴ دقیقه بعد، در پایین همان اجرا بخش **Artifacts** → **`HebrewOsintMonitor-Windows-exe`** را دانلود کنید.
6. فایل `HebrewOsintMonitor.exe` را از zip خارج کنید و دوبار کلیک کنید.

### چه اتفاقی می‌افتد؟
`windows-latest` (ویندوز واقعی) + Python 3.12 + `pywebview>=5.0` + `pyinstaller>=6.0`:
```
pyinstaller --noconfirm --clean --noconsole --onefile --name HebrewOsintMonitor \
  --add-data "ui;ui" --collect-all webview --hidden-import webview.platforms.edgechromium main.py
```
خروجی: **تک‌فایل `HebrewOsintMonitor.exe`** بدون نیاز به نصب پایتون روی رایانهٔ مقصد.

### ساخت محلی روی ویندوز (اختیاری)
```powershell
cd windows_app
py -3.12 -m pip install -r requirements.txt
pyinstaller --noconfirm --clean --noconsole --onefile --name HebrewOsintMonitor --add-data "ui;ui" --collect-all webview --hidden-import webview.platforms.edgechromium main.py
# خروجی: dist\HebrewOsintMonitor.exe
```

### اجرای بدون ساخت (توسعه/تست)
```powershell
cd windows_app
py -3.12 -m pip install -r requirements.txt
py -3.12 main.py
```

---

## ساختار پوشه

```
windows_app/
├── main.py                            ← پوستهٔ pywebview + پل JavaScript (ذخیرهٔ نشانک‌ها، باز کردن لینک، خروجی JSON)
├── ui/
│   └── hebrew-osint-desktop.html      ← همان رابط کاربری تک‌فایلِ «نسخهٔ فوری» (کاملاً یکسان)
├── requirements.txt                   ← pywebview>=5.0 , pyinstaller>=6.0
├── build-windows.yml                  ← گردش‌کار GitHub Actions (کپی شود به .github/workflows/build-windows.yml)
└── README_FA.md                       ← همین راهنما
```

## جزئیات نسخهٔ EXE

- **عنوان پنجره:** «رصد عبری · ایکس و یوتیوب» — اندازهٔ اولیه ۱۲۸۰×۸۲۰، حداقل ۹۰۰×۶۰۰، پس‌زمینهٔ تیره `#0b1020`.
- **موتور نمایش:** Microsoft Edge WebView2 (کرومیوم). اگر WebView2 نصب نباشد، پیام راهنمای فارسی نشان داده می‌شود و همان HTML در مرورگر پیش‌فرض باز می‌شود.
- **نشان‌شده‌ها:** در `%APPDATA%\HebrewOsintMonitor\bookmarks.json` ذخیره می‌شوند (پس از به‌روزرسانی برنامه هم می‌مانند). تنظیمات در حافظهٔ پایدار WebView2 (`%APPDATA%\HebrewOsintMonitor\webview`) نگه داشته می‌شوند.
- **باز کردن لینک‌ها:** همهٔ لینک‌های ایکس/یوتیوب/گیت‌هاب در مرورگر پیش‌فرض ویندوز باز می‌شوند (داخل پنجرهٔ برنامه نه).
- **خروجی JSON نشان‌شده‌ها:** در پوشهٔ `Documents` ذخیره می‌شود؛ ورود JSON با انتخاب فایل انجام می‌شود.
- **تنظیمات اتصال:** شناسهٔ پیش‌فرض مخزن `roohollahraf-arch/Roohollahraff` است و از تب «منابع و تنظیمات» قابل تغییر است.
- **شفافیت داده:** یادداشت‌های صداقت جمع‌آور (۶ مورد) در پایین داشبورد و تب تنظیمات نمایش داده می‌شود؛ فقط ایکس و یوتیوب رصد می‌شود.

## نکات و عیب‌یابی

| مشکل | راه‌حل |
|---|---|
| «موتور WebView2 پیدا نشد» | نصب [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) یا استفاده از نسخهٔ HTML در Chrome/Edge |
| داده‌ها بارگذاری نمی‌شوند | اینترنت را بررسی کنید؛ در تنظیمات، شناسهٔ مخزن را `roohollahraf-arch/Roohollahraff` بگذارید و «ذخیره و همگام‌سازی» را بزنید |
| اعلان مرورگر نمایش داده نمی‌شود | اجازهٔ Notification را در مرورگر بدهید؛ در غیر این صورت هشدار درون‌برنامه‌ای (Toast) نمایش داده می‌شود |
| Windows Defender هشدار SmartScreen می‌دهد | چون EXE تازه ساخته شده و امضای تجاری ندارد؛ «More info → Run anyway» |
| دیدن پیام‌های عیب‌یابی | متغیر محیطی `HEBREW_OSINT_DEBUG=1` را ست کنید تا ابزار توسعه‌دهنده فعال شود |
