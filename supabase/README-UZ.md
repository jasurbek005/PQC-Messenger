# PQC Messenger • 13-E2

Frankfurt loyihasi zufswxmeinjbexahmhri uchun ikkala migratsiya qo‘llandi. pqc-relay v1 ACTIVE. Android 1.3 pilot debug APK yig‘ildi. Telefonlar o‘rtasidagi aloqa hali tekshirilmagan. Maxfiy yozishmalar uchun ishlatmang.

## Tuzilishi

InternetRelay faqat standart 20 belgili loyiha manzilida /functions/v1/pqc-relay prefiksini qo‘shadi. Boshqa WSS serverlar va LAN yo‘li saqlanadi. Ushbu variant Supabase Edge Functions va PostgreSQL orqali ishlaydi. Alohida Ubuntu server, Oracle yoki DuckDNS kerak emas.

Bitta QR yoki ID orqali birinchi uchrashuv uchun ikki telefon ham tarmoqda bo‘lishi kerak. QR kutish oynasi taxminan 90 soniya. Server 12 belgili ID orqali vaqtinchalik uchrashuvni tashkil qiladi. Ikkala tomon barcha 8 guruhni mustaqil kanal orqali solishtirishi kerak. Ochiq kalitlar, vaqtinchalik bir martalik ulanish ruxsatlari va PQCH paketlari PostgreSQL orqali almashiladi. Tasdiqlangan PQCM ichidagi pochta kalitlarini Android boshqaradi.

## Amaldagi loyiha

Migratsiyalarni qayta bajarmang. pqc13 sxemasini Data API ga qo‘shmang. pg_cron har besh daqiqada muddati tugagan yozuvlarni tozalaydi. verify_jwt=false faqat pqc-relay uchun. Funksiya WebSocket ulanishidan avval o‘z ruxsat kodini yoki bir martalik chiptani tekshiradi. SUPABASE_DB_URL serverda qoladi. Taklif migratsiyasida aynan shu loyiha manzili yozilgan.

## Kali Linux

Arxivni bo‘sh katalogga chiqaring. Shu katalogda bash save.sh buyrug‘i 13-D, 13-E yoki avvalgi 13-E2 holatidan mos patchni tanlaydi va lokal commit yaratadi. Bu qadam APK ni ishlatish uchun shart emas. Boshqa ishchi katalogni birinchi argument sifatida berish mumkin.

APK yuklanmasa python3 restore.py eski ~/PQC-ID-12-recovered/PQC-Messenger-debug.apk orqali aynan shu APK ni tiklaydi. Natija ~/PQC-ID-13-pilot/PQC-Messenger-debug.apk . Oldingi fayllar o‘zgarmaydi.

Manbadan yig‘ish uchun android katalogida ./gradlew -Pandroid.useAndroidX=true -PpqcPilot=true :app:assembleDebug ishlating. Mahalliy imzo tayyor APK imzosidan farq qilishi mumkin. Pilot paketi com.example.pqcmessenger.idchat.pilot. U alohida ID oladi, oldingi tarix ko‘chmaydi.

## Yakuniy telefon sinovi uchun

1. Bir xil pilot APK ni har ikki telefonga o‘rnating. Eski ilovani o‘chirmang.
2. Faqat loyiha egasi https://supabase.com/dashboard/project/zufswxmeinjbexahmhri/sql/new sahifasida first-invite.sql matnini bajaradi. PQCN1 qatorini chatga, Git ga yoki skrinshotga joylamang.
3. A telefonida “Taklif yaratish • Mening QR kodim” tugmasini bosing. PQCN1 qatorini kiriting. zufswxmeinjbexahmhri.supabase.co manzilini tekshiring.
4. B telefonida “QR skanerlash” tugmasini bosing. QR ham maxfiy kodni tashiydi. ID usulida ikkala telefonda shu server kodini tanlang, A taklif ochsin, B “ID orqali ulanish” orqali A ning ID sini kiritsin.
5. Sakkiz guruhni mustaqil solishtiring. Farq bo‘lsa tasdiqlamang. Keyin ikki xil tarmoqda xabar, oflayn yetkazish, qayta ulanish va bildirishnomalarni tekshiring.

## Chegaralar

Bu yopiq kichik guruh uchun. Guruh kodi egasi uchrashuv oynasini band qila oladi. Kodni ommaga tarqatmang. Server trafik vaqti, ID, aloqa metama’lumotlari va tasdiq turini ko‘radi. Bitta qutiga 100 kutilayotgan xabar, bir kunda 200 xabar, jami 256 quti chegarasi qo‘yilgan. Bu hajm hisobidagi kafolat emas. Loyihaning umumiy bazasi va trafik kvotasini ham kuzating. Ulanishlar va so‘rovlar cheklangan. IP sarlavhasi mavjud bo‘lmasa ulanishlar umumiy limitni bo‘lishadi.

Funksiya uzoq ulanishni 125 soniyadan so‘ng yopadi. Platforma bundan oldin ham yopishi mumkin. MailSync chatdagi ulanishni qayta ochadi. Birinchi juftlash uzilsa yangi taklif kerak. Xabarlar yetti kungacha olinadi. Free loyiha uzoq vaqt ishlatilmasa pauzaga tushishi mumkin. VPS uchun 13-E paketidagi backup.sh va ubuntu.sh ushbu variantda ishlatilmaydi.

## 13-F • Server QR orqali birinchi sozlash

Pilot 1.3.1 avvalgi 1.3 pilot paketini yangilaydi. 1.2 alohida qoladi. Yangi migratsiya kerak emas. Telefon sinovini yakuniy bosqichga qoldiring.

Kali Linux uchun python3-tk va python3-qrcode kerak. Loyiha ildizidan python3 supabase/server_qr.py buyrug‘ini ishga tushiring. SQL Editor orqali olingan PQCN1 qatorini kichik oynaga joylang. Kodni terminalga yoki onlayn QR xizmatiga yubormang. Nusxa olish tarixidan ham o‘chiring. Dastur QR ni faylga yozmaydi. Oyna 60 soniyadan keyin yopiladi, lekin kirish kodi amal qilishda davom etadi.

A telefonida “QR skanerlash” orqali kompyuterdagi kodni oling va server nomini tekshiring. “Taklif yaratish” ni bosing. B telefoni faqat A telefonining taklif QR kodini skanerlaydi. ID usuli uchun B ham server kodini oldindan sozlaydi. Ikkala telefonda 8 guruhni solishtiring. Kompyuter QR kodi va kontakt taklifi doimiy guruh ruxsatini o‘z ichiga oladi. Ularni ommaga tarqatmang. Server tanlangani tarmoq ulanishi tasdiqlanganini anglatmaydi.
