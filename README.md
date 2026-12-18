# RelayLab

Репозиторий: https://github.com/toximu/relay-lab.
Предоставленный запуск CI: https://github.com/toximu/relay-lab/actions/runs/50268563509. Проверка verify успешно завершена на коммите b570385 (подтверждение в docs/evidence/ci-success.png).

Учебная CLI-утилита: один процесс, два UDP-клиента A/B, TURN relay echo,
Refresh и повторные Allocate/Delete. Простой последовательный код, стандартная
библиотека Python, без фреймворков и сторонних зависимостей.

## Быстрый запуск из исходников

Нужны **Python 3.13.9**, Docker Engine и Docker Compose v2+. В корне проекта:

```sh
python3 scripts/lab.py churn
```

Команда собирает запускаемый пакет, создаёт `.env` со случайным паролем,
поднимает локальный coturn, выполняет **10 циклов × 5 echo**, сохраняет
`reports/churn.json` и журнал coturn, затем удаляет контейнеры и сеть.
Сначала Docker скачает `coturn/coturn:4.6.3` и `python:3.13.9-slim`.
Порты на хост не публикуются. Если подсеть 172.30.0.0/24 уже занята,
нужно согласованно поменять адреса в Compose, конфигурации сервера и CLI.
Фиксированный адрес имеет только coturn. Адрес CLI выдаёт Docker автоматически.
Перед запуском и после него скрипт удаляет контейнеры `cli` текущего Compose-проекта
в состояниях created/exited/dead. Активный CLI блокирует новый запуск.
Это исправляет повторный запуск после ошибки `Address already in use`:
раньше всем CLI-контейнерам задавался один и тот же IP 172.30.0.3.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/build.py
python3 dist/relaylab.pyz --help
python3 dist/relaylab.pyz --dry-run
python3 scripts/lab.py smoke
python3 scripts/lab.py experiments
```

`smoke` — 2 × 3 echo и отрицательный тест без permission на B.
`experiments` — P1 stable ×3, P2 churn ×3 и P3 controlled stop ×1;
перед каждым измерением отдельный warm-up. Процессы идут последовательно.
Все измеряемые P1/P2 используют по 50 payload размером 256 байт.

## Запуск скачанного пакета без сборки

Скачать `relaylab-v1.0.zip` и `SHA256SUMS` из одного GitHub Release/CI artifact
в новую папку. Проверить и распаковать:

```sh
sha256sum --check SHA256SUMS
python3 -m zipfile -e relaylab-v1.0.zip relaylab-release
cd relaylab-release
python3 relaylab.pyz --help
python3 relaylab.pyz --dry-run
python3 scripts/lab.py churn
```

Сборщик исходников в дистрибутив не входит; Dockerfile копирует уже готовый
`dist/relaylab.pyz`. CPython остаётся необходимой runtime-средой.
В CI пакет распаковывается в `/tmp/relaylab-package`; smoke запускается из него.

## Интерфейс

По умолчанию: `--server coturn --allowed-ip 172.30.0.2 --profile churn
--rate 5 --duration 60 --budget 1000 --payload-size 256 --report reports/run.json`.

Профили: `churn` (10 × 5), `stable` (1 × 50), `smoke` (2 × 3),
`warmup` (1 × 1), `stop` (управляемая отмена после двух echo).
Последний ожидаемо возвращает код 1 с `cycles_cancelled=1`.
Успешная полная проверка — код 0; ошибка/отмена — 1; ошибка CLI — 2.
Ctrl+C останавливает новые операции и запускает cleanup.
Имена пользователя и пароль берутся только из `TURN_USERNAME` / `TURN_PASSWORD`.
Не задавайте пароль аргументом CLI. `.env` исключён из Git и архива.

`--dry-run` проверяет диапазоны и адрес, не обращается к DNS и не отправляет UDP.
Настоящий запуск разрешает DNS-имя, требует ровно заданный частный IPv4 и
соединяет UDP-сокеты только с ним на порту 3478. Этот режим предназначен для
приложенного изолированного Compose-стенда. Сам по себе частный IP не доказывает
изоляцию произвольной внешней сети.

## Как работает обмен

На A и B: Binding → Allocate → 401 → новый подписанный Allocate → relay address.
Один повтор после подписанного 438; 300 ALTERNATE-SERVER отклоняется.
У каждого клиента отдельный исходный UDP-порт. A разрешает relay B, B — relay A.
CreatePermission действует на IP, поэтому точный порт дополнительно проверяется
в XOR-PEER-ADDRESS при приёме Data indications.

Маршрут: A socket → coturn → relay A → relay B → coturn → B socket;
обратно B отправляет неизменные байты через свой relay. Payload содержит
`RLQ1`, случайный run ID, cycle ID, sequence ID и случайное тело из `secrets`.
Только B отвечает на запрос; A проверяет результат и никогда не эхоирует его.
Повторы и чужие ID не увеличивают verified. ID и SHA-256 сохраняются,
сами бинарные payload не логируются. В каждом цикле Refresh обоих клиентов
проходит в середине серии; после серии — Refresh(0) на исходных сокетах.

Оба сокета UDP-connected к coturn, отправки возможны только через `Budget.send`.
`udp_destinations` в JSON должен содержать один адрес coturn:3478.
Исходный код и этот счётчик подтверждают маршрут на стороне клиента;
для независимого сетевого доказательства нужен захват пакетов на Docker bridge.

## Ограничители и протокол

- Один limiter: 1..20 отправок/с, по умолчанию 5, включая control/data/retries/delete.
  Минимальный интервал между отправками `1/rate`; пропущенные интервалы не догоняются.
- Новые операции ≤60 с; текущая операция отменяется на deadline. Отдельный drain
  не используется. Cleanup пары ≤10 с, общий deadline ≤110 с.
- Бюджет ≤1000; последние 100 зарезервированы под cleanup. Payload 64..512 байт,
  датаграмма ≤1200 байт. Одновременно максимум две allocations, coturn quota=5.
- После неподтверждённой очистки новые пары не создаются. При потерянном ответе
  Allocate тоже предпринимается Refresh(0); закрытие сокета не считается удалением.
- Relay должен иметь IP coturn и порт 49160..49179. Peers берутся только из
  полученных адресов A/B. Серверный ACL разрешает только собственный relay IP.
- Учебный UDP timeout: 3 отправки с RTO 0.5/1/2 с, один transaction ID.
  Это сокращённый профиль, а не все 7 отправок RFC. Echo deadline 1.5 с.
- Реализован только IPv4/UDP long-term HMAC-SHA1 с ASCII credentials и MD5 key.
  Нет SHA-256 negotiation, SASLprep Unicode, IPv6, ICE, WebRTC, TCP/TLS/DTLS.
  MESSAGE-INTEGRITY обязателен для подписанных ответов; FINGERPRINT проверяется,
  когда присутствует. Проверяются STUN header, TLV, required attrs, ID, method/class.

Протокол: [RFC 8489](https://www.rfc-editor.org/rfc/rfc8489.html),
[RFC 8656](https://www.rfc-editor.org/rfc/rfc8656.html).
Независимый integrity/fingerprint fixture: [RFC 5769 §2.2](https://www.rfc-editor.org/rfc/rfc5769.html#section-2.2).
Настройка ACL: [coturn README](https://github.com/coturn/coturn/blob/4.6.3/README.turnserver).

## Отчёты и интерпретация

`echo_sent = verified + timeout + mismatch + cancelled`; duplicate/foreign —
дополнительные события и в баланс попыток не входят. Bytes verified учитываются
один раз на успешно проверенный payload A→B→A, без удвоения за обратный путь.
RTT измеряется монотонными часами от фактической отправки A до проверки A;
включает ожидание limiter перед echo B. p50/p95 — nearest rank, только verified,
с `latency_n`. Goodput = verified bytes / observation_s, включая control и cleanup.
Фактический rate = число всех датаграмм / (последняя отправка − первая).
На конечном коротком интервале этот показатель может чуть превышать установленный
rate из-за n отправок и n−1 интервалов; лимит обеспечивает межпакетный интервал.
Timeout echo не равен сетевой потере: возможны permissions, задержка, deadline,
ошибка peer или приложения. `cleanup_unconfirmed` и lifetime сохраняются явно.
Серверный остаток не измеряется: `server_remainder_verified=false` даже при ACK delete.
Для вывода об утечках сравните серверные allocations/сокеты после последовательных
серий и истечения lifetime, а также журнал удаления allocations.

По заданным данным D3: 50 = 47 + 2 + 1; success 94%, timeout 4%, mismatch 2%;
UDP rate 130/15 = 8.67 датаграмм/с; goodput 47×256/15 = 802.13 Б/с;
p50 = 10 мс, p95 = 19 мс, n=20. Это учебные данные, не собственный прогон.

## CI и публикация

`.github/workflows/ci.yml`: push/PR — unit → build → распаковка пакета → Docker
echo-smoke → churn 10×5 → upload; workflow_dispatch дополнительно запускает P1–P3.
Отчёты сохраняются и при ошибке, retention=90 дней (если политика репозитория
позволяет). На тег v* job release публикует только проверенный пакет и checksum.
GitHub Release сохраняет файлы до удаления владельцем; не удаляйте ≥30 дней.

Этапы v0.1/v0.2/v1.0 описаны в отчёте как план. Отдельных исторических тегов
v0.1/v0.2 нет. Репозиторий загружен, verify успешно выполнен на b570385,
тег v1.0 и скачиваемый пакет опубликованы. Итоговый PDF, Word и сырые
JSON/CSV находятся в docs/ и reports/.

## Фактическая проверка этой поставки

Unit-тесты и запуск распакованного пакета в help/dry-run проверены локально.
18.12.2026 пользователь выполнил Docker-прогоны вне среды Codex:

| Прогон | Результат | Allocations / delete / unknown |
|---|---|---|
| Smoke | 2 цикла, 6/6 echo | 4 / 4 / 0 |
| Отдельный churn | 10 циклов, 50/50 echo | 20 / 20 / 0 |
| P1 stable ×3 | По 50/50 echo, всего 150/150 | По 2 / 2 / 0 |
| P2 churn ×3 | По 50/50 echo, всего 150/150 | По 20 / 20 / 0 |
| P3 stop | 2/2 echo, 1 cancelled cycle | 2 / 2 / 0 |
| Без permission на B | Доставка заблокирована, тест пройден | Cleanup подтверждён |

У P1/P2 timeout/mismatch/duplicate=0; перед каждым измерением отдельный warm-up.
Средний goodput по трём повторам: stable 575.360 Б/с,
churn 291.749 Б/с.
В stable: p50=200.687…200.834 мс, p95=201.134…201.932 мс;
в churn: p50=200.651…200.705 мс, p95=201.188…201.259 мс (n=50 в каждом).
RTT включает ожидание общего limiter перед ответом B. При churn отправлено
220 UDP-датаграмм против 112 stable. Эти прогоны не измеряют предел сервера.
Allocate вернул lifetime=60 с; Refresh — 600 с.

В P3 `cycles=0/1`, `ok=false` и exit=1 ожидаемы: после двух echo выставлен
stop-флаг и подтверждено удаление обеих allocations. Отдельная проверка
сигнала ОС Ctrl+C не выполнялась.

Полная серия P1–P3 сохранена и проверена (`experiment_complete=true`).
При одном из повторных запусков адрес CLI был занят. Фиксированный IP CLI
заменён на автоматический. Затем в сети обнаружилась запись уже удалённого
контейнера; пользователь отключил её через `docker network disconnect -f`
и подтвердил удаление сети. После этого эксперименты выполнены ещё раз.

Клиент получил все ACK delete. В конце сохранённого журнала coturn счётчик
allocations равен 2; независимого снимка после удаления нет.
Поэтому `server_remainder_verified=false` сохранено. Результаты отдельных
пакетов и серверных ресурсов нужно оценивать раздельно.

Проверка сырых файлов и экспорт CSV:

```sh
python3 scripts/summarize_reports.py
```

Результаты: `reports/run-validation.json`, `reports/metrics.csv`.
`reports/local-validation-2026-12-17.json` и `docker-access.log` описывают проверку
17.12 в ограниченной среде Codex; они не опровергают новые Docker-прогоны.
CI подтверждён: verify на b570385 завершился успешно за 1 мин 42 с; весь workflow — 1 мин 44 с, опубликовано 2 CI-артефакта. Job release успешно завершён (подтверждён пользователем). Выпуск: https://github.com/toximu/relay-lab/releases/tag/v1.0. Скачанный ZIP проверен по SHA-256; help, dry-run и Docker churn работают: 10/10 циклов, 50/50 echo, 20/20 удалений, cleanup_unconfirmed=0. Контейнер coturn и сеть release-check_lab удалены. Сырой отчёт сохранён как reports/downloaded-churn.json, проверка скачивания — reports/download-validation.json.
PDF и редактируемый Word с формами A–E находятся в `docs/`.

ИИ использовался при подготовке кода, тестов и пояснений; локальные проверки
и ограничения выполнения указаны отдельно. Это фактическое описание помощи.

SHA-256 скачанного выпуска v1.0: `c088b95af067e39d998d52032c00a1a497ac04cfb11fbdcd7f6a095c7231502c`.
