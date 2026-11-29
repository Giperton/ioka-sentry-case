# Тестовое задание: локальный Sentry и CI/CD

**Вариант:** Docker Compose. **Версия:** официальный `getsentry/self-hosted` 26.11.0,
закреплённый по tag и commit в `UPSTREAM.lock`. В этом репозитории находятся только
настройки, автоматизация и эксплуатационные процедуры. Исходный Compose и миграции
берутся из официального релиза, а не переписываются вручную.

## Архитектура

```mermaid
flowchart LR
  SDK[SDK в приложениях] --> N[nginx: 127.0.0.1:9000]
  N --> R[Relay]
  N --> W[Sentry web]
  R --> K[Kafka]
  K --> C[Consumers / Snuba]
  C --> CH[ClickHouse]
  W --> PG[PostgreSQL]
  W --> V[Redis]
  W --> FS[Файловое хранилище]
  C --> CH
```

Официальный Compose также разворачивает остальные сервисы Sentry (taskbroker,
symbolicator и др.). Профиль `feature-complete` включает consumer для Session Replays.
Только nginx публикуется на loopback; базы и брокер доступны внутри сети Compose.
Это локальная демонстрация, не HA и не готовый production-кластер.

## Требования к машине

- Linux x86-64 с **AVX2**, 4 CPU, 16 GB RAM + 16 GB swap, не меньше 20 GB
  свободного диска; для комфортной работы лучше 32 GB RAM.
- Docker Engine и Compose 2.32.2 или новее, Git, Python 3, curl.
- Пользователь должен иметь доступ к Docker daemon. На выделенном стенде это
  может быть членство в группе `docker`; оно даёт привилегии уровня root.

Актуальный ClickHouse релиза 26.11.0 требует AVX2. Проверка `preflight.sh`
останавливает установку на несовместимом CPU до создания контейнеров. Минимальные
ресурсы и AVX2 подтверждены [официальной инструкцией Sentry](https://develop.sentry.dev/self-hosted/).

## Локальный запуск

```bash
unzip ioka-sentry-case.zip
cd ioka-sentry-case
./scripts/deploy.sh
```

Скрипт скачивает только закреплённый релиз в `.state/self-hosted`, создаёт
`.state/self-hosted/.env.custom` с случайным секретом (права `0600`), проверяет
хост, вызывает официальный `install.sh`, поднимает Compose и проверяет страницу
входа. Первый запуск может быть долгим: скачиваются образы и выполняются миграции.
Откройте <http://127.0.0.1:9000/>. После установки создайте администратора:

```bash
cd .state/self-hosted
docker compose --env-file .env --env-file .env.custom run --rm web createuser
```

Состояние, секреты и данные остаются на целевой машине. Скрипт не удаляет volumes
и отказывается подхватывать существующие глобальные `sentry-*` volumes от другой
инсталляции. Сервисный ключ Sentry создаёт официальный installer в
`sentry/config.yml`; каталог `.state` имеет права `0700` и исключён из Git.
Для повторного запуска используется тот же каталог `.state` — ключи не ротируются.

Неприватные настройки меняются через переменные окружения **перед первым запуском**
или в локальном `.state/self-hosted/.env.custom` после него: профиль, loopback-порт,
retention и число taskworker-процессов заданы в `.env.example`. После изменения
настроек повторно запустите `./scripts/deploy.sh`; официальный installer применит
необходимые миграции. Для переезда на другую версию нужен отдельный план обновления
с учётом [обязательных промежуточных релизов](https://develop.sentry.dev/self-hosted/releases/).

Пример первичной настройки:

```bash
SENTRY_BIND=127.0.0.1:9100 SENTRY_EVENT_RETENTION_DAYS=14 ./scripts/deploy.sh
```

После запуска на нестандартном порту проверяйте соответствующий URL. Профиль
`errors-only` экономит ресурсы, но отключает Replay; поэтому установщик этого
задания требует `feature-complete`.

## CI/CD

Файл `.github/workflows/ci.yml` содержит четыре стадии:

1. **test** — синтаксис shell и тесты генерации конфигурации, включая защиту от
   публичного bind и слабого секрета.
2. **validate** — скачивание закреплённого upstream, `docker compose config` и
   проверка итоговой модели: нужные сервисы, Replay consumer, loopback-порт,
   отсутствие плавающих тегов и дефолтного секрета.
3. **security** — Trivy сканирует репозиторий на секреты и ошибки конфигурации,
   затем образы Sentry и ClickHouse на исправимые критические уязвимости.
   Найденная проблема блокирует деплой; исключения не прячутся автоматически.
4. **deploy** — ручной `workflow_dispatch` только из `main`, после трёх зелёных
   стадий и проверки GitHub Environment `local-sentry`. Запуск на отдельном
   self-hosted runner с меткой `sentry-local` и постоянным каталогом,
   заданным переменной GitHub Environment `SENTRY_STATE_DIR`. В PR деплой не выполняется.

Для рабочего деплоя владелец runner заранее создаёт каталог (например,
`/srv/ioka-sentry-case`), задаёт его абсолютный путь как переменную Environment
`SENTRY_STATE_DIR` и даёт runner-пользователю доступ к Docker. В Environment
`local-sentry` стоит включить required reviewers и защиту ветки `main`.
Секреты на GitHub не нужны: они создаются на runner и сохраняются в его
постоянном закрытом каталоге. Нельзя запускать этот deploy job на общем runner,
который обрабатывает чужой код.

## Проверки и восстановление

```bash
python3 -m unittest discover -s tests -v
./scripts/fetch_upstream.sh
python3 scripts/configure.py
cd .state/self-hosted
docker compose --env-file .env --env-file .env.custom config --quiet
docker compose --env-file .env --env-file .env.custom config --format json | python3 ../../scripts/check_compose.py
docker compose --env-file .env --env-file .env.custom ps
```

После первого входа создайте проект и отправьте тестовое исключение через SDK;
проверьте появление issue в UI. Для Replay нужен браузерный SDK с включённой
интеграцией и ненулевой долей записей. Проверка сквозного Replay описана в
`TROUBLESHOOTING.md`.

Для повторяемой проверки Replay создайте отдельный проект **Browser JavaScript**,
включите **Session Replay** в его Loader Script и откройте SSH-туннель к порту
`127.0.0.1:9000` Sentry. На клиентской машине из корня репозитория запустите
тестовую страницу:

```bash
python3 -m http.server 8765 --bind 127.0.0.1 --directory smoke
```

Откройте <http://127.0.0.1:8765/replay.html>, вставьте в поле скопированный из Sentry тег
Loader Script, дождитесь готовности SDK, выполните несколько кликов и отправьте
тестовую ошибку. Затем проверьте, что ошибка появилась в Issues, а в Replays
доступна запись с кликами и ошибкой. Страница `smoke/replay.html` не хранит DSN:
поле очищается до запуска записи. Для теста достаточно стандартной настройки
`replaysOnErrorSampleRate: 1.0`; регулярные сессии по умолчанию семплируются реже.

Все четыре сценария инцидентов, команды диагностики, меры восстановления и
проверки после фикса находятся в `TROUBLESHOOTING.md`.
Порядок показа решения — в `DEMO.md`; четыре изолированные учебные тренировки
описаны в `INCIDENT-LAB.md`. Они не меняют работающий стенд Sentry.

## Результат проверки

На рабочей WSL-станции CPU Intel i5-3470 не имеет AVX2, поэтому полный стек
проверен на отдельной Debian 13 VM с AVX2. Ручной GitHub Actions deploy поднял
закреплённый релиз 26.11.0. Проверены HTTP-ответ страницы входа, авторизация,
Python exception через SDK и воспроизведение браузерной Session Replay с кликами
и ошибкой. Факты, идентификаторы событий и границы проверки записаны в
`VALIDATION.md`.
