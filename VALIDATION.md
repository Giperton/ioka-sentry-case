# Протокол проверки · 28–29.11.2026

## Статические проверки и CI/CD

| Проверка | Результат |
|---|---|
| Pin официального `getsentry/self-hosted` 26.11.0 | SHA `ed4000de385bcd8393f588b28bd320d512b2f165` совпал с `UPSTREAM.lock` и checkout на VM |
| `bash -n scripts/*.sh` | Успешно |
| `python3 -m unittest discover -s tests -v` | 6 тестов прошли |
| `actionlint` v1.7.7 с `.github/actionlint.yaml` | Ошибок нет |
| `docker compose ... config --quiet` и `scripts/check_compose.py` | Контракт сервисов, Replay и loopback прошёл |
| Trivy v0.74.0, сканирование репозитория | 0 находок уровня HIGH/CRITICAL при локальном прогоне |
| GitHub Actions `test`, `validate`, `security`, `deploy` | Ручной запуск `#2` завершился успешно всеми четырьмя jobs ([deploy job](https://github.com/Giperton/ioka-sentry-case/actions/runs/46133849377/job/140944944712)). Запуск после push `c935bcd`: `test`, `validate`, `security` успешны, `deploy` пропущен по условию workflow. Логи отдельных шагов не выгружались; runtime отдельно проверен по SSH |
| Изолированные тренировки инцидентов | Четыре сценария `incident-lab.py` прошли локально; вывод сохранён в `incident-lab-results.txt` |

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
`TROUBLESHOOTING.md`; ключевые читающие команды диагностики сверены с
установленным Compose 26.11.0 и выполнены на VM.

| Пункт | Что проверено | Что не проверено |
|---|---|---|
| 4.1 ClickHouse после аварийного отключения | `healthy`, 0 рестартов, OOM `false`; `migrations_local` сейчас существует. В журнале был временный `Code: 60` на запрос к этой таблице, признаков повреждения или ошибок ФС не найдено. Том `sentry-clickhouse` существует | Аварийное отключение и restore не выполнялись; `/mnt/backup` отсутствует, отдельный диск для бэкапа на VM не обнаружен |
| 4.2 OOM при всплеске событий | На хосте 13 GiB доступной RAM, swap не используется, OOM в журнале ядра и у проверенных контейнеров нет. `SENTRY_TASKWORKER_CONCURRENCY=2`; у taskworker и ClickHouse нет лимита памяти контейнера | OOM и нагрузочный тест не создавались; значения при пике и Kafka lag не измерялись |
| 4.3 Диск 99% | ФС занята на 28%, inode на 7%; `docker system df` показывает 11,08 GB образов и 1,837 GB томов. В `/var/lib/containerd` около 11 GB, в `/var/lib/docker` лишь 168 MB; объём, доступный для очистки Docker, пренебрежимо мал | Заполнение диска и восстановление после `ENOSPC` не моделировались |
| 4.4 Session Replay | `feature-complete` и `organizations:session-replay` включены; consumer, Snuba API, ClickHouse и web здоровы. В последних 200 строках логов Relay и Snuba совпадений по ошибкам нет; запись с кликами и ошибкой воспроизведена в UI | Искусственный отказ Replay не моделировался |

## Границы проверки

- Восстановление после повреждения ClickHouse, OOM и заполнения диска описано в
  `TROUBLESHOOTING.md`, но инциденты и restore на этой VM не моделировались.
- Тренировки из `INCIDENT-LAB.md` используют учебные файлы, процессы, tmpfs и
  HTTP-сервис; они не проверяют восстановление реальных компонентов Sentry.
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
