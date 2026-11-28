# Протокол проверки · 28.11.2026

## Статические проверки и CI/CD

| Проверка | Результат |
|---|---|
| Pin официального `getsentry/self-hosted` 26.11.0 | SHA `ed4000de385bcd8393f588b28bd320d512b2f165` совпал с `UPSTREAM.lock` и checkout на VM |
| `bash -n scripts/*.sh` | Успешно |
| `python3 -m unittest discover -s tests -v` | 6 тестов прошли |
| `actionlint` v1.7.7 с `.github/actionlint.yaml` | Ошибок нет |
| `docker compose ... config --quiet` и `scripts/check_compose.py` | Контракт сервисов, Replay и loopback прошёл |
| Trivy v0.74.0, сканирование репозитория | 0 находок уровня HIGH/CRITICAL при локальном прогоне |
| GitHub Actions `test`, `validate`, `security`, `deploy` | Владелец сообщил об успешном ручном запуске всех стадий; runtime деплоя отдельно проверен по SSH. Логи CI в рамках этой проверки не выгружались |

## Runtime на выделенной VM

Проверено по SSH на `dev-sentry` (Debian 13, 4 vCPU с AVX2, 31 GiB RAM,
15 GiB swap). Установка на исходной WSL-станции с Intel i5-3470 невозможна:
CPU не поддерживает AVX2; preflight корректно останавливает запуск.

| Проверка | Факт на VM |
|---|---|
| GitHub self-hosted runner | Служба `actions.runner.Giperton-ioka-sentry-case.dev-sentry` активна под `ansible`, в журнале `Listening for Jobs` |
| Каталог состояния | `/srv/ioka-sentry-case`, владелец `ansible`, права `0700`; `.env.custom` имеет `0600` |
| Установленный upstream | Тег `26.11.0`, SHA `ed4000de385bcd8393f588b28bd320d512b2f165` |
| Docker Compose | 53 контейнера `Up`; 45 с healthcheck в состоянии `healthy`, 0 `unhealthy` |
| ClickHouse и Replay consumer | ClickHouse `healthy`; `snuba-replays-consumer` запущен |
| Сетевая публикация | Только nginx на `127.0.0.1:9000`; `GET /auth/login/` вернул HTTP 200 |
| Диск после установки | 34 GiB свободно на файловой системе VM |

## Сквозная проверка

1. Администратор создан через `web createuser`; владелец успешно вошёл через
   SSH-туннель к `127.0.0.1:9000`.
2. В проекте `python_ioka_smoke` Python SDK отправил `RuntimeError:
   ioka-sentry-case smoke test`. Событие с ID
   `2393b681fc994d388076f5a05c834172` открыто в UI Sentry.
3. В проекте `javascript_ioka_replay_smoke` Loader Script с включённым Session
   Replay записал тестовую страницу, сохранённую в репозитории как
   `smoke/replay.html`. Ошибка `ioka replay smoke test` с ID
   `20c7af5b94ba405cb7ef61c67e7fe1f4` открыта в UI.
4. В UI открыт Replay длительностью около 45 секунд: видны клики на 00:25,
   00:27 и 00:33 и одна ошибка. Текст на воспроизведённой странице замаскирован
   стандартной настройкой SDK.

Эти наблюдения подтверждают приём ошибок и полный путь Session Replay от
браузерного SDK до воспроизведения в UI.

## Сверка с пунктом 4 задания

Исходный PDF заканчивается пунктом 4.4. Все четыре сценария описаны в
`TROUBLESHOOTING.md`; статическая сверка команд выполнена на установленном
Compose 26.11.0.

| Пункт | Что проверено | Что не проверено |
|---|---|---|
| 4.1 ClickHouse после аварийного отключения | Сервис и том `sentry-clickhouse` существуют; процедура разделяет копию повреждённого тома и восстановление из исправного backup | Аварийное отключение и restore не выполнялись |
| 4.2 OOM при всплеске событий | Сервис `taskworker` существует; upstream использует `SENTRY_TASKWORKER_CONCURRENCY` | OOM и нагрузочный тест не создавались |
| 4.3 Диск 99% | Тома ClickHouse, PostgreSQL и Kafka и сервис `seaweedfs` существуют; проверен свободный диск VM | Заполнение диска и восстановление после `ENOSPC` не моделировались |
| 4.4 Session Replay | `snuba-replays-consumer` запущен; запись с кликами и ошибкой воспроизведена в UI | Искусственный отказ Replay не моделировался |

## Границы проверки

- Восстановление после повреждения ClickHouse, OOM и заполнения диска описано в
  `TROUBLESHOOTING.md`, но инциденты и restore на этой VM не моделировались.
- Длительная нагрузка, устойчивость после перезагрузки VM и доставка SMTP-писем
  не проверялись.
- В `Settings → Warnings` осталось предупреждение: `Sentry SDK not initialized:
  no DSN available. Set 'backend_dsn' in SENTRY_SDK_CONFIG or ensure an internal
  project key exists.` Оно относится к SDK самого сервера Sentry, а не к приёму
  событий внешних проектов. Проверка настроек и БД после создания проектов
  показала `SENTRY_PROJECT=1`, проект `internal` с ID `1` и его ключ; параметр
  `backend_dsn` не задан. Предупреждение могло сохраниться с момента первого
  запуска до создания внутреннего проекта. Его исчезновение после перезапуска и
  доставка внутренних ошибок отдельно не проверялись; замечание остаётся открытым.
- Стек развёрнут на одном хосте, без HA и внешнего публичного endpoint.
