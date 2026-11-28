# Troubleshooting: Sentry self-hosted 26.11.0 / Docker Compose

Рабочий каталог: `${SENTRY_STATE_DIR:-.state}/self-hosted`. На выделенной VM этого
кейса перед диагностикой выполните `export SENTRY_STATE_DIR=/srv/ioka-sentry-case`;
при локальном запуске из корня репозитория переменную можно не задавать. Во всех
примерах выполняйте команды из этого каталога:

```bash
cd "${SENTRY_STATE_DIR:-.state}/self-hosted"
dc() { docker compose --env-file .env --env-file .env.custom "$@"; }
dc ps -a
```

В Docker Compose циклический рестарт виден как `Restarting`; термин
`CrashLoopBackOff` относится к Kubernetes. Диагностика одинакова по смыслу:
сначала причина и состояние данных, затем изменение. До удаления данных или
перезапуска всех компонентов фиксируйте время инцидента и доступный backup.

## 1. ClickHouse перезапускается после аварийного отключения

**Локализация.** Отделить реальное повреждение part/metadata от OOM, заполнения
диска, ошибки прав или несовместимости версии/CPU:

```bash
dc ps -a clickhouse
dc logs --tail=200 clickhouse
docker inspect "$(dc ps -q clickhouse)" --format 'exit={{.State.ExitCode}} oom={{.State.OOMKilled}} restarts={{.RestartCount}}'
df -h; df -i
docker volume inspect sentry-clickhouse --format '{{.Mountpoint}}'
dmesg -T | tail -100  # ошибки диска, ФС, OOM
```

**Ограничение ущерба.** Остановить генерацию новых событий на входе, зафиксировать
логи и время последней успешной записи. Остановить ClickHouse перед копированием
его named volume. Снять побайтовый snapshot или tar-архив на *другой* диск:

```bash
dc stop clickhouse
BACKUP_DIR=/mnt/backup/sentry-incident-$(date +%Y%m%d-%H%M%S)
mkdir -p "$BACKUP_DIR"
df -h "$BACKUP_DIR"  # убедиться, что это отдельный носитель с запасом места
docker run --rm -v sentry-clickhouse:/source:ro \
  -v "$BACKUP_DIR:/backup" alpine:3.20 \
  tar -C /source -czf /backup/clickhouse-before-repair.tgz .
sha256sum "$BACKUP_DIR/clickhouse-before-repair.tgz"
```

Снятый выше архив — копия состояния **после инцидента** для анализа. Он может
содержать то же повреждение и не является годным источником восстановления.

**Восстановление.** Если причина была в диске/памяти, исправить её и повторно
запустить `dc up -d clickhouse`; затем проверить `dc logs` и health. При
доказанном повреждении выбрать проверенный backup, сделанный **до** инцидента,
сверить его дату, контрольную сумму и результат предыдущего тестового restore.
Если такого backup или реплики нет, сохранить повреждённый том и разбирать
восстановление отдельных данных отдельно; автоматически поднимать его копию как
исправную нельзя. Годный backup восстанавливать **в новый volume**:

```bash
read -rp 'Абсолютный путь к проверенному архиву ClickHouse ДО инцидента: ' GOOD_BACKUP
if [[ "$GOOD_BACKUP" != /* || ! -r "$GOOD_BACKUP" ]] ||
   ! tar -tzf "$GOOD_BACKUP" >/dev/null; then
  echo 'Нет читаемого исправного архива; восстановление остановлено' >&2
else
  export RECOVERY_VOLUME="sentry-clickhouse-recovery-$(date +%Y%m%d%H%M%S)"
  docker volume create "$RECOVERY_VOLUME" &&
    docker run --rm -v "$RECOVERY_VOLUME:/restore" \
      -v "$(dirname "$GOOD_BACKUP"):/backup:ro" alpine:3.20 \
      tar -C /restore -xzf "/backup/$(basename "$GOOD_BACKUP")"
fi
```

Для переключения тестовой копии создать локальный `recovery.yml` (не коммитить):

```yaml
volumes:
  sentry-clickhouse:
    external: true
    name: ${RECOVERY_VOLUME:?export RECOVERY_VOLUME first}
```

Затем `dc -f docker-compose.yml -f recovery.yml up -d clickhouse` и тем же
набором `-f` проверить `SELECT 1`, `system.tables`, чтение существующих и приём
свежих событий. Оценить расхождение ClickHouse с Kafka/PostgreSQL на момент
backup и возможную потерю событий. Команды `DROP`, удаление
`detached/` или `force_restore_data` без установленной причины могут потерять
данные и в универсальный runbook не включены. RPO равен возрасту годного backup;
у одиночного локального ClickHouse нет реплики, из которой можно автоматически
восстановить потерянные данные.

**После фикса:** `dc ps`, логи ClickHouse/Snuba, тестовое событие через SDK,
наличие его в UI, затем сверка объёма данных и ошибок чтения. Настроить
регулярные согласованные backups и тестовый restore.

## 2. OOM-Killed при всплеске событий

**Диагноз:** определить, кого убил kernel — контейнерный cgroup или весь хост:

```bash
dc ps -a
docker stats --no-stream
docker inspect "$(dc ps -q taskworker)" --format 'oom={{.State.OOMKilled}} exit={{.State.ExitCode}}'
free -h; dmesg -T | grep -Ei 'out of memory|killed process|oom' | tail -30
dc logs --tail=100 relay taskworker snuba-api clickhouse kafka
```

**Стабилизация:** временно снизить поток на стороне SDK/входного прокси,
проверить очередь Kafka и темп обработки, исключить полный диск. Не повышать
все лимиты одновременно: один процесс может вытеснить базы. Если OOM относится
именно к `taskworker`, уменьшить `SENTRY_TASKWORKER_CONCURRENCY` в `.env.custom`
и перезапустить установку по README; число выбирать по измеренной нагрузке.
На проверенной VM уже стоит `2`, поэтому снижение до `1` без подтверждённого OOM
лишь увеличит очередь. Если убит ClickHouse или Kafka, настройка taskworker
может не устранить причину. При постоянной нагрузке добавить RAM/CPU и измерить пики
по компонентам, после чего масштабировать конкретные consumers. Для локальной
машины уменьшить sampling SDK — способ снизить входной поток, но он уменьшит
полноту наблюдения. Настроить alert по memory usage, OOM и Kafka lag.

**Проверка:** зафиксировать отсутствие новых OOM за 30–60 минут, восстановление
health, снижение lag, успешную отправку новых ошибок и Replays. Проверить, что
Sentry не начинает терять события из-за перегрузки Relay.

## 3. Диск 99%, БД read-only или Evicted

В выбранном варианте Compose статус `Evicted` не используется; он появился бы
в Minikube. Здесь база может перестать писать из-за `ENOSPC`, а Docker —
создавать контейнеры и журналы.

```bash
df -h; df -i
docker system df -v
dc ps -a
dc logs --tail=100 clickhouse postgres kafka seaweedfs
docker volume inspect sentry-clickhouse sentry-postgres sentry-kafka
DOCKER_ROOT=$(docker info --format '{{.DockerRootDir}}')
sudo du -xhd1 "$DOCKER_ROOT" 2>/dev/null | sort -h | tail -15
sudo du -xhd1 /var/lib 2>/dev/null | sort -h | tail -15
```

Сверить размер volumes, logs, образов, build cache и свободные inode. На
проверенной VM Docker 29 хранит около 11 GB слоёв в `/var/lib/containerd`,
хотя `DockerRootDir=/var/lib/docker` занимает лишь около 168 MB: измерение
только DockerRootDir пропустит основной расход. Не выполнять
`docker system prune --volumes` и не удалять вручную файлы ClickHouse,
PostgreSQL или containerd.

**Действия по очереди:** ограничить новый входящий трафик; сохранить backup на
другом диске; освободить *проверенный* временный Docker build cache или старые
неиспользуемые образы (`docker builder prune` после проверки `docker system df`);
если объём `RECLAIMABLE` близок к нулю, сразу планировать расширение диска/тома.
Уменьшение
`SENTRY_EVENT_RETENTION_DAYS` в `.env.custom` меняет будущую политику хранения,
но не освобождает место мгновенно. Дождаться/запустить штатную очистку только
после появления свободного места и оценки потери истории.

**Проверка:** запас свободного места и inode, успешные записи в PostgreSQL и
ClickHouse, health всех сервисов, новый тестовый event, отсутствие `ENOSPC` в
логах, настройка алертов на 80/90/95% и скорость заполнения.

## 4. «Replays not available» в интерфейсе

**Первое разветвление:** UI-функция выключена, SDK не отправил запись, индекс
не построен или сегменты недоступны. Одна ошибка события не гарантирует Replay:
у SDK должна быть включена интеграция и ненулевая доля записи, а session должна
дойти до Sentry.

1. Проверить `COMPOSE_PROFILES=feature-complete` в `.env.custom`; профиль
   `errors-only` не поднимает `snuba-replays-consumer`. Проверить, что в
   `sentry/sentry.conf.py` сохранён feature flag `organizations:session-replay`.
2. В браузере открыть DevTools → Network, воспроизвести новую сессию и проверить
   запросы к Relay: ответ 2xx, правильный DSN/project, нет блокировки CSP,
   adblock или proxy. Проверить SDK `replayIntegration`,
   `replaysSessionSampleRate`/`replaysOnErrorSampleRate` и маскировку PII.
3. Проверить серверный путь:

```bash
dc ps relay kafka snuba-replays-consumer snuba-api clickhouse web
dc logs --tail=150 relay snuba-replays-consumer snuba-api web
dc exec clickhouse clickhouse-client --query 'SELECT 1'
```

4. Если ingestion есть, но воспроизведение падает, посмотреть в DevTools
   конкретный ответ API списка Replays и сегментов (403/404/5xx), проверить
   права пользователя, retention, файловое хранилище и ошибки чтения в `web`.
   Сопоставить `replay_id` из события с записью в UI; свежая запись может
   появиться с задержкой обработки.

**Исправление** зависит от развилки: включить нужный профиль/feature flag и
повторить официальный installer; починить SDK/DSN или сетевой блок; восстановить
consumer/ClickHouse/хранилище. После фикса создать *новую* тестовую запись,
проверить её появление и воспроизведение, затем убедиться, что старые записи
не потеряны. Не использовать удаление Kafka topic или ClickHouse таблиц как
универсальный «фикс».
