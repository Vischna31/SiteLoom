# SiteLoom

SiteLoom — универсальный сервис проверяемого аудита сайтов. Специалист выбирает отраслевой профиль, указывает публичный адрес и получает отчёт, в котором у каждого вывода есть цитата, координаты в источнике и ограничения проверки. Автоматический вывод хранится отдельно от решения человека.

Релиз MVP: **v0.1.0**. Ядро — чистая библиотека `audit_core`, кабинет — Django 5.2. Демо-профили описывают вымышленные организации: учебный центр «Вектор Знаний» и магазин «Северный Дом». Это технический аудит, а не юридическое заключение.

Сервис работает без внешних моделей и платных API.

## Что входит в MVP

- Два рабочих профиля и третий демо-профиль `housing_demo`, который подключается только YAML-файлом.
- Чтение HTML, текстовых PDF и таблиц XLSX/CSV с координатами.
- Безопасный обход публичного сайта: проверка URL и IP, лимиты, `robots.txt`, защита от SSRF.
- Снимки с SHA-256 и сроком хранения 30 дней.
- Очередь заданий в БД с отменой для каждого задания.
- Шесть статусов автовывода и отдельное решение специалиста.
- Кабинет и API: запуск, прогресс, карточка критерия, экспорт HTML и JSON.
- Офлайн-демо на синтетических фикстурах без сети.

Отложены OCR, выполнение JavaScript, PDF для руководителя, семантический поиск и коммерческий профиль малого бизнеса. Подробности — в `docs/DESIGN.md` и `docs/DEVIATIONS.md`.

## Чистая установка на Mac

Нужен Python 3.12.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
```

В опубликованном демо посетитель открывает страницу входа и создаёт свой кабинет: имя и пароль, без общего пароля в коде или на странице. У каждого нового пользователя своя организация, заранее заполненная тремя демо-отчётами на вымышленных фикстурах. Чужие проверки не видны. Обход реальных сайтов в демо-режиме выключен.

Отдельно есть общая команда «Команда SiteLoom»: `nikita` (ведущий эксперт), `expert1` и `expert2` (эксперты), `customer` (заказчик). Пароль каждый задаёт сам по одноразовой ссылке, которая действует 7 дней. Ведущий эксперт на странице «Команда» добавляет участников и выпускает новую ссылку.

Для локального входа заранее созданных пользователей задайте пароль только в окружении:

```bash
SITELOOM_DEMO_PASSWORD='ваш-локальный-пароль' python manage.py seed_demo
```

Без этой переменной у этих пользователей нет пригодного пароля.

## Запуск

```bash
python manage.py runserver 127.0.0.1:8000
```

В локальном режиме очередь обрабатывается внутри этого процесса. Отдельный воркер:

```bash
python manage.py run_worker
```

Откройте http://127.0.0.1:8000, зарегистрируйте кабинет или войдите локальным пользователем, если пароль был задан в окружении.

Офлайн-демо без браузера:

```bash
python scripts/demo_offline.py
python -m audit_core.cli evaluate-fixtures fixtures
python manage.py demo_fixtures --case edu_02_contradicted
```

Отчёты появятся в `var/demo/`.

Проверка профилей и тесты:

```bash
python -m audit_core.cli validate-profile profiles/edu_center/v1.0.0.yaml
python -m audit_core.cli validate-profile profiles/ecommerce/v1.0.0.yaml
python -m audit_core.cli validate-profile profiles/housing_demo/v1.0.0.yaml
pytest
```

Тесты не ходят во внешнюю сеть. Для проверки загрузчика используется локальный mock HTTP-стенд.

Удаление просроченных снимков:

```bash
python manage.py purge_snapshots
```

## Docker

Локальный compose поднимает `web` и `worker` на SQLite:

```bash
docker compose up --build
```

PostgreSQL включается профилем и переменной `DATABASE_URL`:

```bash
DATABASE_URL=postgresql://siteloom:siteloom@db:5432/siteloom docker compose --profile postgres up --build
```

Публикация во внешний контур в этот релиз не входит.

## Как добавить третий профиль только конфигурацией

1. Создайте каталог `profiles/<profile_id>/` и файл `profiles/<profile_id>/v1.0.0.yaml`.
2. Укажите `schema_version: "1.0"`, `profile_id`, `profile_version`, `title`, `crawl_hints` и список `criteria`.
3. Общие критерии можно подключить строкой `includes: ["shared/common_contacts.yaml"]`.
4. В критериях используйте только разрешённые операторы: `text_regex`, `keyword_proximity`, `table_columns_match`, `value_extract`, `negation_guard`, `html_xpath_exists`, `html_xpath_text`.
5. Проверьте файл:

```bash
python -m audit_core.cli validate-profile profiles/<profile_id>/v1.0.0.yaml
```

6. Перезапустите сервер. Профиль появится в списке на главной странице и в `GET /api/v1/profiles` без правки Python-кода.

Пример уже лежит в `profiles/housing_demo/v1.0.0.yaml`. Ядро само находит профили в `profiles/*/v*.yaml`.

## Ограничения проверки

Успешная загрузка страницы не доказывает работу поиска или формы. Скан PDF без текстового слоя помечается как нечитаемый: OCR в этом релизе нет. Страницы, которым нужен JavaScript, получают признак `js_required_suspected`.
