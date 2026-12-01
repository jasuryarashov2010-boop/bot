# V1.1 — Tanlov e'lonini kanalga yuborish

## Qo'shilgan imkoniyatlar

- Admin tanlov yaratgandan so'ng e'lon previewini ko'radi.
- Previewda HTML formatlangan post matni va qatnashish tugmasi ko'rsatiladi.
- Admin tasdiqlagandan keyin post `CONTEST_ANNOUNCE_CHANNEL_ID` kanaliga yuboriladi.
- Kanal postidagi tugma yashil `success` uslubida va botning `contest_<id>` deep-linkiga yo'naltiradi.
- Deep-link botni ochganda aynan shu tanlov tafsilotlari ko'rsatiladi.
- `contest_announcements` jadvali e'lon holati, kanal xabar IDsi va xatolik tarixini saqlaydi.
- Yangi jadval mavjud PostgreSQL bazasiga botning `create_all()` startup jarayoni orqali qo'shiladi; mavjud jadvallar yoki yozuvlar o'chirilmaydi.
- Rejalashtirilgan tanlovlar boshlanish vaqtidan oldin ham ro'yxatdan o'tishni qabul qiladi.

## Yangi Environment Variable

`CONTEST_ANNOUNCE_CHANNEL_ID` — tanlov e'lonlari chiqadigan kanalning raqamli IDsi. Agar u bo'sh bo'lsa, `MAIN_CHANNEL_ID` ishlatiladi.

Bot ushbu kanalda administrator bo'lishi va post yuborish huquqiga ega bo'lishi kerak.

## Muhim eslatma

Kanal postining matni HTML parse mode orqali formatlanadi. Inline tugma HTML tag emas; u Telegram `reply_markup` orqali yuboriladi. `style="success"` rang uslubi qo'llanadi, ammo eski Telegram ilovalarida rang standart ko'rinishga tushishi mumkin.
