# Лабораторная работа №4 — газовый каталог

Основа: ветка `rest_api` (`1549287`); пример — `DmitryGoose/chronicles-citation-backend`, ветка `session-auth-lab4`. Требования: https://github.com/iu5git/Web#лабораторная-4.

## Запуск на Windows (PowerShell)

Из корня проекта:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
docker compose up -d
python -m alembic upgrade head
python -m uvicorn main:app --host 127.0.0.1 --port 8080 --reload
```

При существующей `.env` сохраните её значения и добавьте настройки Redis/cookie из `.env.example`. Если БД уже заполнена, повторно загружать seed не нужно. Для пустой БД после миграций импортируйте `seed.sql` через Adminer (8081). Seed сбрасывает последовательности в соответствие с явно указанными id.

Учётная запись `test_user` из seed имеет заглушку `change-me`, а не рабочий пароль. Для создания собственных газов зарегистрируйте нового пользователя через API. Чтобы публиковать прежние газы от имени их создателя, задайте настоящий пароль без изменения id:

```powershell
python scripts/set_password.py test_user
```

Swagger: http://localhost:8080/docs. Доступны 10 REST-методов; прежние HTML-маршруты работают, но исключены из схемы Swagger. Никакого токена в поле Authorize вставлять не требуется: выполненный здесь login установит cookie в браузере. HttpOnly запрещает JavaScript читать cookie, но её видно в DevTools → Application → Cookies.

## Работа с медиа

`POST /api/gases/draft` принимает multipart/form-data: обязательные `name`, `image` (файл), `video` (файл); необязательные `description`, `molar_mass > 0`, `density > 0`. MinIO должен быть запущен. Бакет `gas-media` создаётся автоматически при первом API-обращении к хранилищу. Для просмотра файлов в браузере настройте анонимное чтение бакета в MinIO Console (http://localhost:9001), либо через `mc anonymous set download ALIAS/gas-media`. Данные старого seed ссылаются на бакет `media`; существующие медиа и эти ссылки в рамках ЛР4 не переносятся.

## Как работает авторизация

1. `register`: пароль хранится только как Argon2-хеш.
2. `login`: проверка пароля → случайный `session_id` → `SETEX session:<id> 3600 {user_id, username}` → cookie `gas_session`.
3. Зависимость `get_current_user_id` читает cookie и Redis. Без действующей сессии возвращает 401. Redis недоступен — 503.
4. `creator_id` черновика берётся из сессии. Публикация и удаление работают только для своих записей и разрешённого статуса; чужая запись возвращает 404.
5. Список и лента доступны гостю. Признаки `is_creator` и `is_liked` равны числам 0/1. Истёкшая или неизвестная cookie даёт права гостя при чтении.
6. `logout` удаляет ключ Redis и cookie. Повторное использование старой cookie не восстанавливает вход. Повторный login в том же браузере заменяет предыдущую сессию.

TTL фиксируется при входе и не продлевается при запросах. Cookie: `Path=/`, `HttpOnly`, `SameSite=lax`, `Max-Age=3600`; `Secure` включается через `SESSION_COOKIE_SECURE=true` при работе по HTTPS. Локально HTTP требует `false`.

Изменяющие HTML-маршруты `/add/`, `/publish/{id}`, `/delete/{id}`, `/like/{id}` тоже защищены той же сессией; передавать user_id формой больше нельзя. Отдельная страница входа не добавлялась: демонстрация ЛР4 проходит через Swagger/Postman, SPA — в последующих лабораторных.

## Проверка и скриншоты для защиты

Все скриншоты нужно получить на работающем проекте, пронумеровать и подписать в Word. Автоматические тесты не заменяют скриншоты.

1. Инкогнито: Swagger → login с зарегистрированным пользователем, успешный ответ.
2. Application → Cookies → `gas_session`.
3. Swagger → GET `/api/gases`, `is_creator` для своих записей — 1.
4. Postman, cookie jar пустой: GET списка с фильтром, статус 200.
5. Тот же GET с cookie, статус 200; сравнить `is_creator`.
6. Создать свой черновик с файлами при действующей cookie. Отключить cookie jar в запросе публикации и убрать явный Cookie header: PUT `/api/gases/{gas_id}/publish` → 401.
7. Включить jar или вернуть Cookie header: тот же PUT → 200; видны `status=published`, `published_at`, `creator_id`.
8. Показать запись PostgreSQL и ключ Redis с пользователем и TTL.
9. В StarUML показать Sequence Diagram и `signature` сообщения, ссылающуюся на операцию домена из Class Diagram.

Команды Redis (PowerShell):

```powershell
docker exec gas-redis redis-cli --scan --pattern 'session:*'
docker exec gas-redis redis-cli GET 'session:ВСТАВЬТЕ_SESSION_ID'
docker exec gas-redis redis-cli TTL 'session:ВСТАВЬТЕ_SESSION_ID'
```

SQL для сравнения до/после:

```sql
SELECT id, name, status, creator_id, created_at, published_at
FROM gases ORDER BY id;
```

## Диаграмма последовательности

Исходник сценария: [sequence-lab4.puml](sequence-lab4.puml). Это описание последовательности для переноса в StarUML, а не файл `.mdj` с готовыми связями `signature`.

Участники: Клиент, домен пользователей `/api/users`, домен газов `/api/gases`, MinIO. БД и нативное приложение на диаграмму не добавляются. Для StarUML необходима диаграмма классов: операции должны называться как реальные обработчики, а `signature` сообщений ссылаться на объекты UML Operation. Их имена: `login`, `list_gases`, `save_draft`, `get_draft`, `publish_gas`, `get_feed`, `set_like`; `arguments` содержат существенные поля запроса/ответа. Одного текста на стрелке недостаточно.

Старый ER и отсутствующую диаграмму классов пользователь отложил до этапа исправления ЛР1–3. Поэтому единый итоговый `.mdj` с тремя диаграммами и окончательный РПЗ оформляются на том этапе; это остаётся обязательным условием сдачи, даже при готовом коде ЛР4.

## Техническое задание (текст для приложения РПЗ)

### 1. Цель

1.1. Разработать веб-приложение каталога газов для просмотра физических характеристик, используемых при изучении и расчёте давления газа.

### 2. Назначение

2.1. Гость просматривает опубликованные газы, фильтрует список по молярной массе и открывает видеоленту.

2.2. Создатель после входа добавляет описание газа и медиа, публикует собственные записи, удаляет их и управляет своими лайками.

### 3. Задачи

3.1. Реализовать серверные страницы каталога, ленты и добавления через FastAPI, Jinja2, HTML/CSS.

3.2. Создать PostgreSQL-схему и ORM-модели SQLAlchemy, миграции Alembic.

3.3. Разработать REST API и коллекцию Postman.

3.4. Реализовать аутентификацию Argon2 и авторизацию через Redis/cookie, описать API в Swagger.

3.5. Создать базовый SPA на React, TypeScript, Vite с mock-данными и React-Bootstrap.

3.6. Подключить SPA к API и реализовать интерфейс создателя в соответствии с последующими заданиями курса.

3.7. Завершить SPA и итоговую бизнес-логику по седьмой лабораторной курса.

3.8. Разместить демонстрационный фронтенд на GitHub Pages.

3.9. Подготовить РПЗ, UML/ER-диаграммы в StarUML, таблицу методов и подписанные иллюстрации.

3.10. Вести исходный код и отдельные ветки лабораторных в Git/GitHub.

### 4. Функциональные требования

4.1. HTTP API предоставляет 10 методов из таблицы ниже. Системные поля не редактируются клиентом. Удалённые записи исключаются из выдачи.

4.2. Меню итогового SPA содержит плитку, ленту, добавление и вход. Доступ к добавлению предоставляется после входа. Переходы просмотра используют GET списка и ленты, выход — POST logout.

4.3. Страница аутентификации итогового SPA вызывает POST register/login; после входа получает session cookie; выход вызывает POST logout. В ЛР4 сценарий выполняется в Swagger.

4.4. Плитка отображает опубликованные газы и фильтр диапазона молярной массы через GET `/api/gases`; признак создателя управляет доступностью действий с собственными записями. Удаление — DELETE `/api/gases/{id}`.

4.5. Лента через GET `/api/gases/feed` показывает газ, видео, лайки и список дополнительных характеристик с названиями и значениями. С параметром `gas_id` открывается конкретный газ; `next=true` выбирает следующий опубликованный по фактическому id с закольцовыванием. POST like разрешён только вошедшему пользователю.

4.6. Добавление доступно создателю: GET draft возвращает его единственный черновик; POST draft создаёт/обновляет его с изображением и видео; PUT publish переводит собственный черновик в опубликованное состояние и принимает необязательный список характеристик. Названия хранятся в `gas_attributes`, а значения для каждого газа — в таблице связи `gas_attribute_values`. Обратный переход запрещён.

### 5. Требования к аппаратному обеспечению

5.1. Для локального учебного стенда: сервер с 4 логическими ядрами, 8 ГБ ОЗУ и не менее 10 ГБ свободного места, увеличиваемого по объёму медиа.

5.2. Клиент: двухъядерный процессор, 4 ГБ ОЗУ, экран от 1280×720 и сетевое соединение с сервером.

5.3. Это исходные требования учебного стенда; расчёт по пользователям, RPS и росту БД выполняется в ЛР5.

### 6. Требования к программному обеспечению

6.1. Сервер: Python 3.12+, FastAPI 0.100+, Uvicorn 0.23+, SQLAlchemy 2.0+ с asyncio, asyncpg 0.29+, Alembic 1.13+, Argon2-cffi 23.1+, redis-py 5–6; полный список — requirements.txt. Для сдачи зафиксировать фактически установленные версии командой `python -m pip freeze`.

6.2. Инфраструктура: PostgreSQL 15, Redis 7, MinIO, Docker Compose v2. Текущие образы MinIO и Adminer используют latest; точные версии следует указать по локально запущенным образам.

6.3. Клиент: Windows 10/11 и актуальный браузер с поддержкой cookie и HTML5 video. Средства демонстрации: Swagger UI, Postman, StarUML. Итоговый SPA: React, TypeScript, Vite, React-Bootstrap; точные версии фиксируются package-lock.json при ЛР5.

## Таблица методов веб-сервиса

| № | Метод | URL | Доступ | Входные данные | Выходные данные |
|---|---|---|---|---|---|
| 1 | GET | `/api/gases` | Все | Query: molar_mass_min/max: float? | Массив газов + is_creator: 0/1 |
| 2 | GET | `/api/gases/feed` | Все | Query: gas_id: int?, next: bool=false | Плоский объект газа с полями attributes: массив {name: string, value: string}, likes: int, is_liked: 0/1 |
| 3 | GET | `/api/gases/draft` | Создатель | session cookie | Объект своего черновика либо 404 |
| 4 | POST | `/api/gases/draft` | Создатель | Form: name: string, image/video: file?, description: string?, molar_mass/density: float? | 201, объект черновика |
| 5 | PUT | `/api/gases/{gas_id}/publish` | Владелец | Path: gas_id: int, cookie. JSON: description: string?, molar_mass/density: float?, attributes: массив {name: string, value: string}? | Объект с status=published, published_at |
| 6 | DELETE | `/api/gases/{gas_id}` | Владелец | Path: gas_id: int, cookie | 204, пустое тело |
| 7 | POST | `/api/gases/{gas_id}/like` | Создатель | Path: gas_id: int; Query: liked: 0/1; cookie | 204, пустое тело |
| 8 | POST | `/api/users/register` | Все | JSON: username: string(3–50), password: string(8–128) | 201, id: int, username: string |
| 9 | POST | `/api/users/login` | Все | JSON: username, password | id: int, username: string, expires_in: int; Set-Cookie |
| 10 | POST | `/api/users/logout` | Создатель | session cookie | detail: string; удаление cookie |

Объект газа содержит id и creator_id (int), name, image_key, video_key, image_url, video_url и status (string), molar_mass и density (float или null), description (string или null), created_at (datetime) и published_at (datetime или null). Пароль и password_hash не возвращаются. Логическое удаление устанавливает status=deleted.

## Автоматическая проверка

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Тесты используют SQLite, FakeRedis и заглушку MinIO: проверяют HTTP-запросы к приложению, хеширование, cookie, TTL, logout, замену сессии, 401/503, права владельца, multipart POST и публикацию. Это не проверка развёрнутых PostgreSQL/Redis/MinIO; полный стенд и скриншоты проверяются отдельно по сценарию выше.
