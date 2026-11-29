# Пошаговая демонстрация для Ioka

## 1. Покажите исходники и запустите тесты

Из корня проекта покажите UPSTREAM.lock, .env.example и .github/workflows/ci.yml. Затем выполните:

```bash
cat UPSTREAM.lock
for f in scripts/*.sh; do bash -n "$f" || exit 1; done
python3 -m unittest discover -s tests -v
```

Ожидаемый результат — шесть тестов прошли.

## 2. Проверьте параметры Compose

Выполните на машине с Docker Compose из чистой копии решения. Сгенерированная модель передаётся проверке через stdin.

```bash
./scripts/fetch_upstream.sh
python3 scripts/configure.py
(
  set -e -o pipefail
  cd .state/self-hosted
  docker compose --env-file .env --env-file .env.custom config --quiet
  docker compose --env-file .env --env-file .env.custom config --format json |
    python3 ../../scripts/check_compose.py
)
```

Обе проверки должны завершиться с кодом 0. Покажите проверку порта nginx и потребителя Replay в scripts/check_compose.py.

## 3. Покажите пайплайн

Откройте GitHub Actions и выберите Sentry infrastructure. Покажите test, validate и security. Затем покажите deploy, его зависимости, ручной запуск из main и выделенный runner. Для показа действующего стенда повторный деплой не требуется.

## 4. Проверьте стенд

Выполните на ВМ:

```bash
cd /srv/ioka-sentry-case/self-hosted
dc() { docker compose --env-file .env --env-file .env.custom "$@"; }
dc ps
curl -fsS -o /dev/null -w 'HTTP %{http_code}\n' http://127.0.0.1:9000/auth/login/
dc exec -T clickhouse clickhouse-client --query 'SELECT 1'
```

Покажите HTTP 200, ответ 1 от ClickHouse и запущенный snuba-replays-consumer.

## 5. Покажите результат в интерфейсе

На своём компьютере откройте SSH-туннель. Подставьте настроенный SSH-алиас стенда:

```bash
ssh -N -L 127.0.0.1:9000:127.0.0.1:9000 demo-sentry
```

Откройте http://127.0.0.1:9000/. В Issues покажите ошибку проекта python_ioka_smoke. В Replays откройте запись проекта javascript_ioka_replay_smoke и покажите клики и отметку ошибки.

Для новой записи запустите тестовую страницу из корня проекта:

```bash
python3 -m http.server 8765 --bind 127.0.0.1 --directory smoke
```

Откройте http://127.0.0.1:8765/replay.html. Вставьте Loader Script от тестового браузерного проекта с включённым Session Replay. Сделайте несколько кликов, отправьте тестовую ошибку и найдите новую запись в Replays.

## 6. Разберите четыре инцидента

Откройте TROUBLESHOOTING.md. Для каждого сценария покажите, с какой команды начнёте, по каким признакам выберете действие и как подтвердите восстановление.

## 7. Покажите четыре тренировки

Откройте [INCIDENT-LAB.md](INCIDENT-LAB.md). Команды можно выполнить на Linux или WSL из каталога с `incident-lab.py`. Для показа сохранён исходный вывод в `incident-lab-results.txt`.
