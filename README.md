# Adhkar-mizou1984 — Enigma2 Full HD Plugin

<p align="center">
  <img src="icon_128.png" width="112" alt="Adhkar-mizou1984 icon" />
</p>

بلوجن **Adhkar-mizou1984** لأجهزة **Enigma2** (OpenATV، OpenATV، OpenPLi، OpenBH، VTi، Egami، Pure2) بسكين **Full HD (1920×1080)** ودعم كامل للغة العربية مع التشكيل الكامل لجميع الأذكار.

## المميزات الرئيسية

- عرض **أذكار الصباح والمساء** والأذكار الدورية بشكل أنيق فوق شاشة التلفاز.
- سكين **Full HD (1920×1080)** بتصميم **زمردي ذهبي** مع إمكانية التبديل بين 4 سمات.
- تحكم كامل في **أحجام الخطوط** (العنوان 34px / المتن 38px / المصدر 21px).
- تحكم سهل في **موضع الظهور** (9 مواضع جاهزة أو إحداثيات X / Y مخصصة).
- زر **MENU** للدخول المباشر إلى إعدادات البلوجن وتعديل جميع الخيارات من الريموت.
- زر **أخضر (التحديث التلقائي)** للتحقق من أحدث إصدار وتحميل ملف `.ipk` من GitHub وتثبيته تلقائياً.
- متوافق مع **Python 2.7 و Python 3.x**.

## التثبيت عبر Telnet / SSH

```bash
wget -O /tmp/enigma2-plugin-extensions-adhkar-mizou1984_1.0.2_all.ipk "https://github.com/mizouh1984/Adhkar-mizou1984/releases/download/v1.0.2/enigma2-plugin-extensions-adhkar-mizou1984_1.0.2_all.ipk"
opkg install --force-overwrite /tmp/enigma2-plugin-extensions-adhkar-mizou1984_1.0.2_all.ipk
reboot
```

أو عبر إرسال ملف `enigma2-plugin-extensions-adhkar-mizou1984_1.0.2_all.ipk` إلى مجلد `/tmp` باستخدام برنامج FTP / DCC ثم تنفيذ:

```bash
opkg install --force-overwrite /tmp/enigma2-plugin-extensions-adhkar-mizou1984_1.0.2_all.ipk
```

## استخدام أزرار الريموت داخل البلوجن

| الزر | الوظيفة |
| :--- | :--- |
| `MENU` | فتح شاشة إعدادات البلوجن الكاملة |
| `OK` / `يمين` / `يسار` | التنقل بين الأذكار |
| `الأصفر` | التبديل بين أذكار الصباح والمساء والمتفرقة |
| `الأزرق` | فتح متصفح الأذكار الكامل |
| `الأخضر` | فحص وتحميل التحديث التلقائي من GitHub |
| `EXIT` / `الأحمر` | إغلاق شاشة الذكر |

## الإعدادات الحالية المضمنة في هذا البناء

- **وقت أذكار الصباح:** `06:30` (مفعّل)
- **وقت أذكار المساء:** `17:45` (مفعّل)
- **التنبيه الدوري:** كل `30` دقيقة (مفعّل)
- **الإحداثيات على الشاشة:** `X=310, Y=756, W=1300, H=268`
- **رابط التحديث التلقائي:** `https://raw.githubusercontent.com/mizouh1984/Adhkar-mizou1984/main/version.json`

## بناء ملف IPK تلقائياً عبر GitHub Actions

عند رفع هذا المستودع إلى GitHub وإنشاء وسم إصدار مثل `v1.0.2`، يقوم سير العمل `.github/workflows/build-ipk.yml` ببناء ملف `.ipk` وإرفاقه تلقائياً في صفحة **Releases**.
