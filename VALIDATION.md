# Протокол проверки · 27.11.2026

| Проверка | Результат |
|---|---|
| Pin официального `getsentry/self-hosted` 26.11.0 | SHA `ed4000de385bcd8393f588b28bd320d512b2f165` совпал |
| `bash -n scripts/*.sh` | Успешно |
| `python3 -m unittest discover -s tests -v` | 6 тестов прошли |
| `actionlint` v1.7.7 с `.github/actionlint.yaml` | Ошибок нет |
| `docker compose ... config --quiet` | Успешно на зафиксированном upstream |
| `docker compose ... config --format json \| python3 scripts/check_compose.py` | Контракт сервисов, Replay и loopback прошёл |
| Trivy v0.74.0 `fs --scanners secret,misconfig --severity HIGH,CRITICAL` | 0 находок |
| Запуск полного стека в этой WSL | Не выполнялся: CPU i5-3470 не имеет AVX2, swap 4 GB |
| Trivy image scan | Локально не завершён: загрузка vulnerability DB из registry превысила 70 секунд; в CI stage настроен, результат нужно получить при первом запуске workflow |

В текущей среде `preflight.sh` под `sudo` корректно останавливает установку с
сообщением об отсутствии AVX2. На совместимом хосте остаются обязательными
первый `./scripts/deploy.sh`, создание пользователя, тестовое исключение через
SDK и тестовая запись Replay. До них нельзя считать runtime-проверку завершённой.
