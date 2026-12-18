# PQC ID 1.3 • Doimiy server

Bu yopiq guruh uchun dastlabki versiya. Hali ishga tushirib sinalmagan. Uni maxfiy yozishmalar yoki ommaviy xizmat uchun ishlatmang.

## Qayerga joylanadi

Internetdan kirish mumkin bo‘lgan doimiy Linux server, unga yo‘naltirilgan domen yoki subdomen, Python 3, Docker Engine va Docker Compose v2 kerak. Noutbukni o‘chirib qo‘yganda ham ishlashi uchun server alohida bo‘lishi kerak. Server sotib olinmagan va DNS avtomatik yaratilmaydi.

1. Domenning A yozuvini serverning ommaviy IPv4 manziliga bog‘lang. IPv6 ishlasa AAAA yozuvini ham sozlang. Caddy oldiga qo‘shimcha proksi qo‘ymang. Tashqaridan 80 va 443 TCP portlari Caddy uchun ochiq, 8080 va 5432 yopiq bo‘lsin. SSH kirishini cheklang.
2. Paketdagi server-bundle.tar.gz faylini serverga ko‘chiring. Alohida bo‘sh katalogga oching. Muqobil usul sifatida yangilangan repozitoriy ildizidan ham ishga tushirish mumkin. Birinchi safar quyidagi namunaviy domenni o‘zingiznikiga almashtiring.

```bash
tar -xzf server-bundle.tar.gz
cd server/phase13
bash deploy.sh chat.example.org
```

3. deploy.sh bir marta .env yaratadi. Unda baza parollari va yopiq guruhning umumiy kirish kodi mavjud. Ko‘rsatilgan PQCN1 qatorini faqat guruh a’zolariga yetkazing. Domen va server kodi har ishga tushishda saqlanadi. Keyingi yangilash uchun shu katalogdan bash deploy.sh yetarli. .env faylini almashtirmang, Git ga qo‘shmang.
4. Caddy TLS sertifikatini olib yangilaydi. Docker tizim yuklanganda ishga tushishi kerak. Restart siyosati to‘xtatilgan xizmatni qo‘lda qayta yoqish o‘rnini bosmaydi. Bitta serverning o‘chishi aloqa uzilishiga olib keladi. Bir nechta relay nusxasini ishga tushirmang, dastlabki uchrashuv xotirada saqlanadi.

## Ilova

Ikkala tomon 1.3 ishlatadi. ID yoki QR menyusida server kodini birinchi safar kiriting. Ikkinchi telefon bitta QR orqali ham manzilni oladi. Ikkala telefon dastlab bir vaqtda onlayn bo‘lishi va barcha 8 guruhni mustaqil yo‘l bilan solishtirishi kerak. Eski kontaktlar uchun bu amalni bir marta yangilang. Keyingi safar Kontaktlar va tarix → kontakt → Doimiy internet suhbati. Eski 1.2 suhbatlar alohida qoladi.

Chat ochiq bo‘lganda ulanish avtomatik tiklanadi. Har suhbatdagi “Fonda xabar olish va yuborish” sozlamasi dastlab o‘chiq. U yoqilsa Android internet mavjud bo‘lganda yopiq suhbatlar uchun ham xabarlarni va mahalliy yuborish navbatini davriy sinxronlaydi. Bitta qurilmada 12 tagacha suhbatga yoqish mumkin. Har ishga tushishda 60 soniya yoki 32 almashinuvdan keyin qolgan navbat keyingi safarga qoldiriladi.

15 daqiqa rejalashtirilgan davr. Quvvatni tejash, Android cheklovlari va tarmoq holati kutish muddatini uzaytirishi mumkin. Bu tezkor push xizmati emas. Ilovani majburan to‘xtatish fon ishlarini ham to‘xtatishi mumkin. Android 13 va yuqorida bildirishnoma uchun ruxsat so‘raladi. Ruxsat berilmasa ham fon jadvali saqlanadi. Bildirishnomada xabar matni yoki kim yuborgani ko‘rsatilmaydi. Uni bosganda kontaktning ishonch holati qayta tekshiriladi.

Server qabul qilishi boshqa telefon o‘qiganini bildirmaydi.

## Saqlash

- M1–M4 dan keyin PQCM ichida har yo‘nalish uchun alohida yozish ruxsati va AES-256-GCM kaliti uzatiladi. O‘qish ruxsati qarshi telefonga berilmaydi. Xabar identifikatori, yuboruvchi va qabul qiluvchi kalit izlari shifrlangan xabarga bog‘langan. Uzoq saqlanadigan kalitlarda har xabardan keyin kalitni yangilash mexanizmi yo‘q. Telefon kaliti yo‘qolsa server tarixni tiklamaydi.
- Server guruh kodini, ulanish manzillarini, vaqt, hajm va navbatlar bog‘liqligini ko‘rishi mumkin. Guruh kodi bitta foydalanuvchining alohida hisobi emas. Uni tarqatgan kishi guruhga boshqalarni ham kirita oladi. Kodni almashtirganda har kontakt qayta juftlanadi. Kontakt uchun server domenini avtomatik o‘zgartirish ko‘zda tutilmagan.
- Har xabar 1–4096 bayt. Telefonda har suhbatga 200 tagacha yuborilmagan xabar, ekranda oxirgi 100 ta. Dublikatlarni filtrlash uchun qabul qilingan identifikatorlar qoladi. Mahalliy kalitlar Android Keystore orqali himoyalanadi.
- PostgreSQL tasdiqlanmagan xabarni 7 kungacha beradi. Tasdiq kelganda shifrlangan tanasi olib tashlanadi. Qoldiq yozuvlarni 10 daqiqada bir tozalaydi. Zaxiralar va WAL ichida ma’lumot uzoqroq saqlanishi mumkin. Buzilgan paket tasdiqlanmaydi va tegishli navbatni to‘xtatishi mumkin.
- IP yoki IPv6 /64 uchun daqiqasiga 80 ta ulanish, 20 ta parallel aloqa. Bir qutida 200 ta kutilayotgan xabar, kunlik 500 ta va daqiqasiga 120 ta yuborish so‘rovi. Jami 5000 quti. IP hisoblagichlari jarayon qayta boshlanganda yangilanadi. Qutilar o‘zidan o‘zi o‘chmaydi. Disk va ulanishlar sonini kuzating.

## Saqlab qolish va yangilash

Docker hajmlarini saqlang. docker compose down -v ma’lumotlarni o‘chiradi. Yangilashdan avval server/phase13 ichidan zaxira oling.

```bash
umask 077
docker compose exec -T db pg_dump -U postgres -d pqc -Fc > "pqc-$(date +%Y%m%d-%H%M%S).dump"
```

Zaxira va .env ni alohida himoyalangan joyga ko‘chiring. Bo‘sh yangi serverga tiklash uchun avval o‘sha .env bilan faqat db xizmatini ishga tushiring. Baza tayyor bo‘lgach bo‘sh pqc bazasiga docker compose exec -T db pg_restore -U postgres -d pqc --exit-on-error < nusxa.dump orqali tiklang. So‘ng bash deploy.sh ni bajaring. Ishlayotgan bazaga nusxani ustidan yozmang.

Yakuniy bosqichga APK yig‘ish, imzo mosligi, alohida tarmoqlardagi telefonlar, oflayn navbat, takroriy yetkazish, server qayta yuklanishi va cheklovlarni tekshirish qoldirilgan.

## 13-C • Xabar holatlari

Serverni 13-C manbasidan yangilang, so‘ng ikkala Android qurilmasini bir xil versiyaga o‘tkazing. Eski 13-A server yangi so‘rovlarni tushunmaydi. Yangilangan relay avvalgi 13-A va 13-B mijozlaridan oddiy qabul javobini ham qabul qiladi, lekin ulardan tasdiqlangan yetkazish belgisi kelmaydi. PostgreSQL ishga tushishda queue jadvaliga stage va proof ustunlarini qo‘shadi. Android mavjud xabarlarni saqlagan holda mail_status jadvalini yaratadi.

- ◷ Navbatda — xabar telefonda saqlangan.
- ✓ Server qabul qildi — server saqlash javobini yuborgan.
- ✓✓ Yetkazildi — qabul qiluvchi telefon xabarni tekshirgan, mahalliy bazaga yozgan va tasdiq qaytargan.
- Moviy ✓✓ Ko‘rildi — suhbat oynasi faol paytda xabarning oxirgi satri ekranda ko‘ringan. Bu odam matnni o‘qiganini isbotlamaydi.

Ko‘rildi tasdig‘i har bir suhbatda dastlab o‘chiq. Uni yoqsangiz, ekranga chiqqan oldingi xabarlar ham tasdiqlanishi mumkin. O‘chirish telefondagi jo‘natilmagan ko‘rish tasdiqlarini bekor qiladi. Uzatilayotgan yoki yetkazilgan tasdiqni qaytarib bo‘lmaydi. Fon rejimi faqat yetkazish tasdig‘ini yaratadi.

Tasdiqning shifrlangan tanasi xabar yo‘nalishi, identifikatori va shifrlangan xabar xeshiga bog‘langan. Server tasdiq turini va vaqtini ko‘ra oladi. Holat yuqoriga o‘zgaradi. Serverdagi yozuv muddati dastlabki jo‘natishdan 7 kun, shu sababli keyinroq ochilgan xabar tasdig‘i yuboruvchiga yetmasligi mumkin. Tasdiq yo‘qligi xabar o‘qilmaganini isbotlamaydi.

Ushbu o‘zgarishlarga hali kompilyatsiya va qurilma sinovi o‘tkazilmagan.

## 13-D • Kontaktlar

Kontaktlar va tarix bo‘limida kontaktga bergan mahalliy ismingiz yoki uning ID raqami bo‘yicha qidiring. Kontaktni bosib suhbatni ochish, nom qo‘yish, kalit izini ko‘rish, bloklash yoki o‘chirish mumkin. Ism 48 UTF-16 birlikkacha saqlanadi. Bo‘sh nom eski ismni olib tashlaydi. Ism boshqa telefonga yuborilmaydi. Bir xil ismli kontaktlarni ID va to‘liq kalit izi orqali ajrating.

Bloklash faqat ushbu telefonga taalluqli. Xabarlar va kalitlar saqlanadi, fon jadvali bekor qilinadi. Blok paytida bu kontakt bilan yangi suhbat, ID va QR orqali qayta ulanish ham yopiladi. Oldin jo‘natilgan yoki uzatilayotgan paket qaytarilmaydi. Server qutisi saqlanadi. Blokdan chiqarib suhbatni ochsangiz, muddati o‘tmagan xabarlar va telefondagi jo‘natish navbati qayta ishlanishi mumkin. Fon jadvalini istasangiz qayta yoqing. Mahalliy blokni olib tashlash bekor qilingan kriptografik ishonchni tiklamaydi.

O‘chirish tasdiqlangach, shu qurilmadagi kontakt, uning nomi, LAN arxivi, doimiy yozishmalar, pochta kalitlari, tasdiqlar va xabar navbati olib tashlanadi. Ushbu amal server qutisi, boshqa telefon, tizim zaxiralari yoki alohida sessiya jurnallarini o‘chirmaydi. Diskdan qayta tiklab bo‘lmaslik kafolatlanmaydi. Jarayon uzilsa, Kontaktlar ro‘yxatidan o‘chirishni yana tanlang. Eski pochta kalitlarini almashtirishga ruxsat berilmaydi. Yangidan juftlash uchun ikkinchi qurilmada ham o‘sha kontaktni o‘chirish kerak. Bu ikkinchi qurilmaning ham mahalliy tarixini yo‘qotadi. Tarix kerak bo‘lsa bloklashni tanlang.

13-C ilovasi bloklangan va o‘chirish jarayonidagi holatlarni tanimaydi. Bunday yozuvlar bor paytda eski versiyaga qaytmang. 13-D server protokolini o‘zgartirmaydi. APK va qurilmadagi sinovlar hali bajarilmagan.

## 13-E • Alohida Ubuntu 24.04 serveriga joylash

Ushbu bo‘lim 13-C arxivi o‘rniga yangilangan Git kodidan server paketini yaratadi. Paket tuzish hech qanday faylni internetga yubormaydi.

1. Kali kompyuterida patch saqlanganidan keyin repozitoriy ildizidan `bash server/phase13/package.sh` buyrug‘ini bajaring. Chiqqan papka ichida arxiv va SHA256SUMS bo‘ladi.
2. Alohida Ubuntu 24.04 LTS server kerak. Bepul variant uchun https://www.oracle.com/cloud/free/ sahifasidagi hisob ochish tartibidan foydalanish mumkin. VM yaratishda bepul belgilangan resurslarni tanlang. Namunaviy o‘lcham A1.Flex, 1 OCPU, 4 GB RAM, standart 50 GB disk. Narxni yaratishdan oldin tekshiring. Bepul resurs bo‘lmasa xaridni davom ettirmang. SSH kalit juftligining faqat .pub qismini provayderga kiriting.
3. Ommaviy IPv4 manzili bor public subnet tanlang. Internet uchun TCP 80 va 443, faqat boshqaruvchi IP manzilingiz uchun TCP 22 kirishiga ruxsat bering. Qolgan portlarni ochmang. Bu qoidalar provayder tarmog‘i va serverdagi xavfsizlik devoriga mos bo‘lishi kerak. Skript xavfsizlik devorini o‘zgartirmaydi.
4. https://www.duckdns.org/ orqali bo‘sh nom tanlab, IPv4 yozuviga serverning ommaviy IP manzilini kiriting. Boshqa serverga qaragan IPv6 yozuvi qolmasin. IP o‘zgarganda DuckDNS yozuvini yangilang. Token bu skriptga kerak emas.
5. Kali terminalida arxiv turgan papkaga o‘ting. Quyidagi misollardagi 192.0.2.10, kalit yo‘li va domenni almashtiring. SSH server kalit izini provayder konsoli orqali solishtiring.

```bash
ssh -i ~/.ssh/pqc13 ubuntu@192.0.2.10 'mkdir -p -m 700 ~/pqc-upload'
scp -i ~/.ssh/pqc13 pqc-server.tar.gz SHA256SUMS ubuntu@192.0.2.10:pqc-upload/
ssh -i ~/.ssh/pqc13 ubuntu@192.0.2.10
```

6. Keyingi buyruqlar server terminaliga tegishli. Alohida serverda Docker o‘rnatiladi. Postgres va relay ichki tarmoqda qoladi. Caddy 80 va 443 portlarini egallaydi.

```bash
cd ~/pqc-upload
sha256sum -c SHA256SUMS &&
tar -xzf pqc-server.tar.gz &&
sudo bash server/phase13/ubuntu.sh sizning-nomingiz.duckdns.org
```

Chiqqan PQCN1 qatorini chatga, skrinshotga yoki Git ga qo‘ymang. Kod chiqishi domen, TLS yoki xabar almashish ishlaganini tasdiqlamaydi. Yangi serverga Android ulanadigan sinov oxirgi bosqichda qilinadi.

7. O‘rnatilgan katalog /opt/pqc13/server/phase13. Har kuni server vaqti bilan 03:30 dan boshlab 10 daqiqalik oraliqda PostgreSQL nusxasi /var/backups/pqc13 ga yoziladi. Yetti kunlik mahalliy nusxalar saqlanadi. Eski nusxalar keyingi muvaffaqiyatli yozishdan so‘ng o‘chadi. Server yo‘qolsa shu diskdagi nusxa ham yo‘qoladi. .env fayli va kerakli dump nusxasini serverdan tashqarida alohida himoyalangan joyda saqlang. Skript ularni tashqariga jo‘natmaydi. Yangilashda yangi arxiv bilan 5–6 qadamlarni o‘sha domen uchun takrorlang. Yangilashdan oldin ishlayotgan bazadan nusxa olinadi.

Ushbu o‘rnatish jarayoni hali bajarilmagan. Bepul server resursi va uzluksiz ishlash kafolatlanmaydi.
