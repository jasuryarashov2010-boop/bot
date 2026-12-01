# Asarlar Dunyosi Bot — V1.1

Telegram tanlov, referal, kitobxonlik topshiriqlari va kanal ichidagi Quiz Poll platformasi. Barcha boshqaruv Telegram inline tugmalari orqali amalga oshiriladi; HTML admin panel yo'q.
Inline tugmalarda Telegram qo'llaydigan ko'k (`primary`), yashil (`success`) va qizil (`danger`) uslublar ishlatilgan; eski Telegram mijozlarida rang uslubi standart ko'rinishda chiqishi mumkin.

## Funksiyalar

- Admin tanlov yaratgach, HTML formatdagi e’lonni oldindan ko‘rib, tasdiqlab kanalga yuborishi mumkin. Kanal postining ostida yashil uslubdagi “Tanlovda qatnashish” deep-link tugmasi chiqadi. Tugma foydalanuvchini botdagi aynan shu tanlovga olib kiradi.

- Telegram ID asosida foydalanuvchi profili.
- Tanlovlar va har bir tanlov uchun majburiy kanallar.
- Shaxsiy referal havolalar va tasdiqlangan referal hisoblash.
- Referal reytingi.
- Kitobxonlik topshiriqlarini yaratish va matnli javob yig'ish.
- TXT fayldan kanal Quiz Poll testlarini import qilish.
- Test boshlanish vaqti, poll davomiyligi, savollar oralig'i va natija e'lonini rejalashtirish.
- Poll yopilgandan so'ng umumiy ovoz natijalarini kanalga e'lon qilish.
- Telegram ichidagi admin panel va audit log.

## Muhim: Render Free cheklovlari

Render Free Web Service 15 daqiqa kiruvchi trafik bo'lmasa uyquga ketadi. Bepul Postgres bazasi 30 kundan keyin tugaydi. Bepul Key Value (Redis-compatible) xotirasi restartlarda yo'qolishi mumkin. Shu sababli PostgreSQL — yagona doimiy ma'lumot manbasi; Redis faqat FSM va vaqtinchalik yordamchi xotira uchun ishlatiladi.

Rejalashtirilgan poll savollari PostgreSQLda saqlanadi va Telegram `close_date` orqali pollni mustaqil yopadi. Lekin Render Free xizmatining uyquga ketishi savolni belgilangan vaqtda chiqarishni kechiktirishi mumkin. Sifatli test uchun service doimiy ishlashi kerak; Free rejim faqat sinov/havaskor loyiha uchun.

Render Free Postgres 30 kunlik bo'lgani sababli muhim ma'lumotlar uchun 30 kun tugashidan oldin eksport/ko'chirishni rejalashtiring. Free Redisni hech qachon yagona ma'lumot ombori sifatida ishlatmang.

## 1. BotFather sozlamalari

Inline tugmalar Telegram mijozlari qo‘llasa ko‘k (`primary`), yashil (`success`) va qizil (`danger`) uslubda ko‘rinadi. Bot API tugma uslublari oldindan belgilangan; maxsus HEX rang tanlash mumkin emas. Hozirgi MVP admin huquqlarini `ADMIN_IDS` va `OWNER_ID` orqali boshqaradi; moderatorlar uchun alohida huquq darajalari keyingi kengaytma sifatida qo‘shilishi mumkin.


1. BotFather orqali bot yarating.
2. Tokenni oling.
3. Botni `@asarlarx` kanaliga administrator qiling va post chiqarish huquqini bering.
4. Botni majburiy obuna tekshiriladigan har bir kanalga administrator qiling.
5. `ADMIN_IDS` ga admin Telegram ID larini vergul bilan ajratib kiriting.
6. Tanlov e’lonlari kanalida botga administrator va post joylash huquqini bering.

## 2. Render xizmatlari

Render'da quyidagilarni yarating:

- Web Service: ushbu repositorydan, `render.yaml` orqali.
- PostgreSQL: Render Postgres yarating va Internal Database URL ni `DATABASE_URL` ga kiriting.
- Key Value: Redis-compatible service yarating va Internal URL ni `REDIS_URL` ga kiriting.

Postgres URL `postgres://` yoki `postgresql://` formatida bo'lsa, kod uni `postgresql+asyncpg://` ga avtomatik aylantiradi.

## 3. Environment Variables

`.env.example` dagi qiymatlarni Render Environment bo'limiga kiriting:

- `BOT_TOKEN`
- `BOT_USERNAME`
- `ADMIN_IDS` — masalan `123456789,987654321`
- `OWNER_ID`
- `DATABASE_URL`
- `REDIS_URL`
- `WEBHOOK_SECRET` — kamida 16 belgili tasodifiy sir
- `QUIZ_CHANNEL_ID` — testlar chiqadigan kanalning raqamli ID si, odatda `-100...`
- `CONTEST_ANNOUNCE_CHANNEL_ID` — admin tasdiqlagan tanlov e’lonlari chiqadigan kanal ID si. Bo‘sh bo‘lsa `MAIN_CHANNEL_ID` ishlatiladi.
- `MAIN_CHANNEL_ID` — e’lon kanali uchun ixtiyoriy zaxira kanal ID si.
- `TIMEZONE=Asia/Tashkent`
- `APP_MODE=webhook`

`WEBHOOK_URL` ixtiyoriy: Render'dagi `RENDER_EXTERNAL_URL` avtomatik ishlatiladi. Kerak bo'lsa, WEBHOOK_URL ga `https://service-name.onrender.com` formatida kiriting.

## 4. Deploy

Build command:

```bash
pip install -r requirements.txt
```

Birinchi ishga tushishda bot SQLAlchemy orqali kerakli jadvallarni yaratadi. `alembic/` papkasi keyingi versiyalarda sxema migratsiyalarini yuritish uchun qoldirilgan; yangi migratsiyalar qo‘shilgach ularni alohida deploy bosqichida ishga tushirish kerak.

Start command:

```bash
python -m app.main
```

Render Postgres va Redis URL'lari bir xil regiondagi Internal URL bo'lishi tavsiya etiladi. `healthCheckPath` `/healthz`.

## 5. Mahalliy ishga tushirish

Python 3.11+ kerak.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` ni haqiqiy token, Postgres va Redis URL bilan to'ldiring. Mahalliy test uchun `APP_MODE=polling` qo'ying:

```bash
python -m app.main
```

## 6. TXT quiz fayli formati

`sample_quiz.txt` namunaga qarang. Asosiy format:

```text
TEST: Oq Kema — test
ASAR: Oq Kema
MUALLIF: Chingiz Aytmatov

SAVOL 1:
Asar muallifi kim?

A) Chingiz Aytmatov
B) O‘tkir Hoshimov
C) Abdulla Qahhor
D) Cho‘lpon

TOGRI_JAVOB: A
IZOH: Asar muallifi Chingiz Aytmatov.

---
```

- Fayl `.txt` va UTF-8 bo'lishi kerak.
- Har bir savol `SAVOL n:` bilan boshlanadi.
- Variantlar `A)` ... `L)` formatida va uzluksiz ketma-ketlikda bo'ladi.
- Har savolda 2–12 variant bo'lishi mumkin.
- Har savolda `TOGRI_JAVOB: A` kabi bitta to'g'ri javob belgilanadi.
- `IZOH:` ixtiyoriy, lekin Telegram quiz izohi 200 belgidan oshmasligi kerak.
- Savollar `---` bilan ajratiladi.
- 100 tagacha savol qabul qilinadi.

## 7. Admin paneldan foydalanish

1. Botga `/admin` yuboring.
2. `➕ Yangi tanlov` orqali tanlov yarating.
3. `📢 Majburiy kanallar` orqali tanlovga kanallarni biriktiring. Format: `CHAT_ID | INVITE_URL | KANAL_NOMI`.
4. `📝 TXT Quiz yuklash` ni bosing.
5. Tanlovni tanlang va TXT fayl yuboring.
6. Boshlanish sanasi/vaqti, har bir poll davomiyligi, savollar oralig'i va natija kechikishini kiriting.
7. Jadvalni tekshirib `🚀 Jadvalga qo‘shish` tugmasini bosing.

Har bir savol kanalga Telegram'ning native Quiz Poll ko'rinishida yuboriladi. Kanal pollari anonim bo'lgani uchun bot har bir ovozni kim berganini bilmaydi; yakuniy e'lon umumiy ovozlar va variantlar statistikasi bo'ladi, individual reyting emas.

## 8. Ma'lumotlar xavfsizligi

- Hech qachon `.env` ni GitHub'ga yuklamang.
- Bot tokeni yoki webhook secretni chatlarda ulashmang.
- Botga faqat zarur administrator huquqlarini bering.
- Render Free Postgres ma'lumotlarini muntazam eksport qiling.
- Free Redis restartda tozalanishi mumkin; muhim holatlar Postgresda saqlanadi.

## Tanlov e’lonini kanalga chiqarish

1. Admin `➕ Yangi tanlov` orqali tanlov yaratadi.
2. Bot `👁 E’lonni ko‘rish` tugmasini chiqaradi.
3. Admin kanal posti matni va undagi `🏆 TANLOVDA QATNASHISH` tugmasini previewda ko‘radi.
4. `✅ Kanalga yuborishni tasdiqlash` bosilgach, bot HTML formatdagi postni `CONTEST_ANNOUNCE_CHANNEL_ID` kanaliga jo‘natadi.
5. Tugma `https://t.me/<bot_username>?start=contest_<id>` deep-linkidan foydalanadi. Bot ochilganda foydalanuvchiga aynan shu tanlov haqida ma’lumot va qatnashish tugmasi ko‘rsatiladi. Rejalashtirilgan tanlovda boshlanish vaqtidan oldin ham ro‘yxatdan o‘tish mumkin; ro‘yxatdan o‘tish tanlov yakunlanganda yopiladi.
6. Bitta tanlov uchun bitta e’lon yozuvi saqlanadi; tasdiqlangan e’lon qayta yuborilmaydi.

HTML matn Telegram `parse_mode=HTML` orqali yuboriladi. Tugma HTML tag emas, Telegram inline keyboard tugmasidir. `style=success` zamonaviy Telegram mijozlarida yashil ko‘rinadi; rang ko‘rinishi klient versiyasiga bog‘liq.

## Hozirgi MVP chegaralari

- Quiz natijalari kanal pollarining anonim agregat statistikasi: ovozlar soni va variantlar taqsimoti. Kim qaysi variantga ovoz berganini bot ko‘rmaydi, shu sabab individual quiz ballari yoki quiz bo‘yicha shaxsiy TOP reyting tuzilmaydi. Referal reytingi esa mustaqil ishlaydi.
- Kitobxonlik topshiriqlari matnli javobni qabul qiladi; moderator Telegram orqali 0–10 ball qo‘yishi yoki rad etishi mumkin.
- Sovrinlar tanlov va nominatsiya bo‘yicha saqlanadi. G‘olibni yakuniy tasdiqlash va jismoniy sovrinni topshirish admin tomonidan nazorat qilinadi.
- Render Free xizmatining uyqu rejimi rejalashtirilgan quiz postlarini kechiktirishi mumkin. Vaqti aniq musobaqalar uchun doimiy ishlaydigan hosting tavsiya etiladi.


## UptimeRobot sozlamasi

- Monitor type: HTTP(s)
- URL: `https://<render-service>.onrender.com/healthz`
- Free interval: 5 daqiqa (reja bo‘yicha; UptimeRobot holatiga qarab qayta tekshiruv oralig‘i o‘zgarishi mumkin).
- Kutiladigan javob: HTTP 200 va `{\"ok\": true}` JSON.

UptimeRobot faqat health endpointga HTTP so‘rov yuboradi. U Render Free xizmatining uyquga ketmasligini yoki aniq vaqtdagi musobaqa postlari kechikmasligini kafolatlamaydi. Render Free xizmatlari bo‘yicha amaldagi cheklovlarni Render hujjatlaridan tekshiring.
