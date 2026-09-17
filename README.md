## Настройка создания групп

Telegram Bot API не позволяет боту создавать группы. Для этого используется авторизованный пользовательский аккаунт через Telethon.

1. Получите `TELEGRAM_API_ID` и `TELEGRAM_API_HASH` на https://my.telegram.org.
2. Заполните `.env` по образцу `.env.example`, включая имя бота без `@`.
3. Убедитесь, что таблица `concerts` содержит поля `id`, `title`, `date`, `venue`.
4. Один раз авторизуйте пользовательский аккаунт:

	`python scripts/authorize_telegram.py`

5. Запустите бота и нажмите `/start`. Выберите концерт, чтобы создать группу и пригласить бота.

## Мониторинг соцсетей

Платный поиск через Yandex Search API отключён. Добавляйте профили вручную командой
`/add_social`. Период проверки задаётся переменной
`SOCIAL_CHECK_INTERVAL_SECONDS` (по умолчанию 900 секунд).

Пример:

`/add_social 1 youtube https://www.youtube.com/@artist https://www.youtube.com/feeds/videos.xml?channel_id=CHANNEL_ID`

Проверить сохранённые источники можно командой `/list_socials 1`.

Если сеть блокирует прямой доступ к Telegram API, укажите HTTP-прокси или SOCKS5
через `TELEGRAM_PROXY` и установите `aiohttp-socks` для SOCKS5:

```env
TELEGRAM_PROXY=http://user:password@host:port
```

Для автоматического поиска профилей через Yandex Search API добавьте в `.env`:

```env
YANDEX_API_KEY=ваш_api_ключ
YANDEX_FOLDER_ID=b1...
```

`YANDEX_FOLDER_ID` — идентификатор каталога в AI Studio, а не название проекта.
Ключ не публикуйте и не добавляйте в Git.

Для публикации постов источник должен иметь RSS/Atom-ленту. Найденные профили можно
дополнить лентой напрямую в PostgreSQL:

```sql
UPDATE artist_social_sources
SET feed_url = 'https://example.com/feed.xml'
WHERE id = 1;
```

В `social_posts` хранится уникальный идентификатор каждой публикации, поэтому после
перезапуска уже отправленные записи повторно не публикуются.
