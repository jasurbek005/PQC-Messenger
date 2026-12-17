# PQC Messenger • mobil integratsiya 0.3

Android Studio uchun shu papkani oching. Asosiy Python manbalari tests/handshake ichida qoladi.
Java 17, Android SDK 34. Paket com.example.pqcmessenger.lan3. Eski LAN ilovalari alohida qoladi.

## Integratsiya chegarasi

- HostPacket.java asosiy integrated_message_v1.py bilan bir xil PQCM v1 paketlarini yaratadi va ochadi. Rol, 32 baytli SID, hisoblagich, uzunlik va autentifikatsiya ma’lumotlari mos. Kanal tasdiqlangach Android xabarlari shu kod orqali o‘tadi.
- Confirmation.java integrated_crypto_v1.py uchun M1–M4 sarlavhalari, handshake ID, MacR, MacI, MacA, TH5, sessiya identifikatori va ikkala yo‘nalish kalitlarini hisoblaydi yoki tekshiradi. Kirishdagi umumiy sir va kadrlar alohida kriptografik provayderdan olinishi kerak. Bu qatlam imzo, identifikator ishonchi yoki X-Wing tekshiruvi o‘rnini bosa olmaydi.
- Hozirgi Android ekranida faqat QR sinov rejimi mavjud. Confirmation umumiy modulga ko‘chirilgan. Jonli QR chatida hali chaqirilmaydi. X-Wing, kompozit imzo, doimiy peer trust, tranzaksion o‘rnatish va restart recovery hali Androidga ulanmagan. Avtomatik rejim almashuvi yo‘q.
- QR rejimida har safar yangi sir va nonce ishlatiladi. Hisoblagichlar xotirada, sessiya qayta tiklanmaydi. Xabar tarixi qurilmadagi Keystore kaliti bilan saqlanadi. Yangi suhbatning birinchi xabari avvalgi tarixni almashtiradi. Oxirgi 120 xabar saqlanadi.
- L3 WebSocket matn transporti faqat mobil sinov uchun. PQCM ikkilik paketi Base64 ko‘rinishida. UI limiti 1800 UTF-16 birlik, 5400 bayt. 65536 bayt faqat paket qatlami sinovida tekshiriladi. Yetkazish tasdig‘i yo‘q.

## Kompyuterda tanlangan sinovlar

Repozitoriy ildizidan JDK 17 va Python handshake bog‘liqliklari bilan bajaring.

    python3 -B mobile/android-lan/tests/interop.py
    bash mobile/android-lan/tests/run-smoke.sh

Birinchi sinov Python test_integrated_message_v1.channel orqali vaqtinchalik SQLite bazalarida sintetik LoopbackAdapter bilan o‘rnatilgan sessiyani ishlatadi. Test jarayonlari orasidagi anonim quvurda faqat sintetik material uzatiladi. Ishchi bazalarni ulamang. Java kadrlar va tasdiqlash zanjirini tekshiradi, Python paketini ochadi, qayta kodlangan baytlarni solishtiradi va Python qabul qiladigan javoblarni yaratadi. Ikkinchi sinov Maven Central, curl, aiohttp, qrcode, Pillow va openssl talab qiladi.

## Keyingi qurilma sinovi

Shu papkada bash gradlew :app:assembleDebug bilan yig‘ish mumkin. Sinov serveri uchun python3 pqc_lan.py ishlating. Standart port 8767. Bir xil ishonchli Wi-Fi tarmog‘ida A kompyuter kodini, B faqat A ekranidagi kodni o‘qiydi. Maxfiy telefon kodini hech kimga yubormang. Uni olgan tomon yozib olingan sessiya trafikini ochishi mumkin. Faqat maxfiy bo‘lmagan sinov matnlaridan foydalaning.
