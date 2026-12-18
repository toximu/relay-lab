"""Create a nine-page report from saved measurements (PDF/DOCX exported separately)."""
from html import escape
from pathlib import Path
import json
from statistics import mean

root = Path(__file__).resolve().parents[1]
parts = []
validation = json.loads((root / 'reports/run-validation.json').read_text())
runs = validation['runs']
current_churn = json.loads((root / 'reports/churn-1.json').read_text())
addresses = [e for e in current_churn['events'] if e['action'] == 'allocated'][:2]
stable = [runs[f'stable-{i}.json'] for i in range(1, 4)]
churn = [runs[f'churn-{i}.json'] for i in range(1, 4)]
stop = runs['stop.json']
downloaded = runs['downloaded-churn.json']
mean_stable = mean(d['verified_goodput_Bps'] for d in stable)
mean_churn = mean(d['verified_goodput_Bps'] for d in churn)


def span(data, field):
    return f"{min(d[field] for d in data):.3f}–{max(d[field] for d in data):.3f}"



def endpoint(value):
    return f'{value[0]}:{value[1]}'


def profile_metrics(prefix):
    return '; '.join(
        f"{i}: {runs[f'{prefix}-{i}.json']['p50_ms']:.3f}/{runs[f'{prefix}-{i}.json']['p95_ms']:.3f} мс, "
        f"{runs[f'{prefix}-{i}.json']['verified_goodput_Bps']:.3f} Б/с"
        for i in range(1, 4))



def p(text, style='Body'):
    parts.append(f'<text:p text:style-name="{style}">{escape(text)}</text:p>')


def page(title):
    p(title, 'PageTitle' if parts else 'Title')


def table(headers, rows):
    index = len(parts)
    parts.append(f'<table:table table:name="Table{index}" table:style-name="Table">')
    for _ in headers:
        parts.append('<table:table-column table:style-name="Column"/>')
    for row_index, row in enumerate([headers] + rows):
        parts.append('<table:table-row>')
        for value in row:
            parts.append('<table:table-cell table:style-name="Cell" office:value-type="string">')
            p(str(value), 'Bold' if row_index == 0 else 'Small')
            parts.append('</table:table-cell>')
        parts.append('</table:table-row>')
    parts.append('</table:table>')


page('RelayLab. Формы A–E')
p('Учебный проект: контролируемая проверка TURN по UDP', 'Heading')
p('Фамилия, имя: ____________________. Группа: __________. Обновлено: 18.12.2026.')
p('Язык: Python 3.13.9. Сборка: scripts/build.py. Репозиторий: https://github.com/toximu/relay-lab. Commit CI: b570385. CI прошёл успешно. Ссылка на предоставленный запуск: https://github.com/toximu/relay-lab/actions/runs/50268563509. Выпуск v1.0: https://github.com/toximu/relay-lab/releases/tag/v1.0. Скачанный ZIP проверен по SHA-256; help, dry-run и Docker churn пройдены: 10 циклов, 50/50 echo, 20 подтверждений удаления.')
p('В последней серии P1 и P2 проверены все 300 echo. В P3 программа остановлена после двух echo и получила подтверждения удаления обеих allocations. Отрицательный тест без permission тоже пройден. CI на коммите b570385 завершился успешно. Job release завершился успешно. Скачанный пакет прошёл help/dry-run и 10 циклов churn с 50/50 echo. Контейнер coturn и сеть release-check_lab удалены.')
p('A1. План и границы решения', 'Heading')
table(['Этап (план)', 'Рабочий результат', 'Риск и проверка'], [
 ('v0.1, дни 1–7', 'Compose, help/dry-run, Binding, auth и две allocations.', 'Smoke выполнен: 2 цикла, 4 разных allocations, 6/6 echo; reports/smoke.json. Unit auth/парсера пройдены.'),
 ('v0.2, дни 8–14', 'Permissions в обе стороны; случайный payload A → B → A.', 'Риск: echo идёт напрямую или неверно сравнивается. Код использует только UDP к coturn; byte compare/ID/duplicate проверены unit-тестом.'),
 ('v1.0, дни 15–21', '10 × 5 echo, Refresh/Delete, JSON, CI, пакет.', 'P2: 3×10 циклов, 150/150 echo, 60 delete ACK; P3: отмена и 2 delete ACK. Unit, упаковка и CI пройдены; release опубликован; скачанный пакет проверен: SHA-256, help/dry-run, Docker churn 10×5 и очистка стенда.')])
p('Таблица описывает план трёх этапов. Опубликован тег v1.0; отдельных исторических тегов v0.1 и v0.2 нет.')
p('Код разделён на три основных файла: stun.py разбирает сообщения, client.py работает с TURN-сервером, cli.py запускает сценарии и считает результаты. Клиенты A и B работают последовательно в одном процессе. Budget задаёт общий темп отправки для обоих сокетов.')
p('Используется стандартная библиотека Python. В проекте реализованы только нужные для задания части STUN/TURN: IPv4, UDP и long-term HMAC-SHA1. Поэтому отдельно проверены разбор сообщений и integrity. Обмен двух клиентов с coturn 4.6.3 подтверждён smoke и churn-прогонами.')

page('A2. Паспорт Docker-стенда и защита')
table(['Поле', 'Конфигурация / свидетельство'], [
 ('Образы и старт', 'coturn/coturn:4.6.3; python:3.13.9-slim. python3 scripts/lab.py churn. Фактический digest зафиксирован в reports/images.json: sha256:71c3c990283385567f11794ee692e3a47b66fd9b0bb39e42afbe776e331dd888.'),
 ('Сеть и DNS', 'internal bridge 172.30.0.0/24; coturn 172.30.0.2:3478/udp; адрес CLI теперь динамический (в измерениях был 172.30.0.3). Relay 49160–49179. DNS проверяет разрешённый IPv4.'),
 ('Изоляция и ACL', 'Нет ports и host network. denied-peer-ip=весь IPv4; allowed-peer-ip=172.30.0.2. TCP/TLS/DTLS и multicast отключены.'),
 ('Auth и secrets', 'realm relaylab.local; lt-cred-mech; username/password из env. init_env.py генерирует случайный пароль в .env с правами 0600. Файл не попадает в архив/Git.'),
 ('Runtime и адреса', f'Python {current_churn["runtime"]}; Linux 6.17.10, glibc 2.41. Первый цикл churn-1: A {endpoint(addresses[0]["local"]) } → relay {endpoint(addresses[0]["relay"]) }; B {endpoint(addresses[1]["local"]) } → relay {endpoint(addresses[1]["relay"]) }.')])
table(['Защита', 'Реализация / проверка'], [
 ('A/B и quota', 'Два UDP-connected сокета; одновременно максимум 2 allocations; total-quota=user-quota=5. При cleanup_unconfirmed следующий цикл запрещён.'),
 ('Rate', 'Budget.send общий для A/B, control/data/retries/delete. По умолчанию 5/с, максимум 20/с, без догоняющего всплеска. Unit: test_limiter_no_burst_or_catchup.'),
 ('Время и бюджет', 'Новые операции ≤60 с; текущая отменяется на deadline. Cleanup пары ≤10 с; общий deadline ≤110 с. ≤1000 отправок, 100 зарезервированы под cleanup.'),
 ('Размер и peer', 'Payload 64–512 Б; UDP ≤1200 Б. Peer берётся из второй собственной allocation и проверяется по IP/порту. Публичные IP отклоняются до DNS/UDP.'),
 ('Остановка', 'SIGINT задаёт stop; finally делает Refresh(0). Без ответа: cleanup_unconfirmed + server lifetime. Само закрытие сокета не считается удалением.'),
 ('Redirect и отчёт', '300 не обрабатывается переходом на другой сервер. В JSON нет password, realm/nonce или полного бинарного payload. Сохраняются IDs и SHA-256.')])
p('Оба UDP-сокета соединены только с coturn:3478. Все отправки проходят через Budget.send; в JSON поле udp_destinations содержит один адрес сервера. Это подтверждает маршрут со стороны программы. Отдельный захват трафика на Docker bridge не выполнялся.')

page('B1. TURN-сценарий и поток данных')
table(['Шаг', 'Method/class и атрибуты', 'Код / факт'], [
 ('Два сокета, Binding', 'Binding request 0x0001 → success 0x0101; XOR-MAPPED-ADDRESS.', 'Client.__init__, allocate; connected UDP проверяет отправителя ядром ОС.'),
 ('Allocate/auth A и B', 'Allocate request 0x0003; REQUESTED-TRANSPORT=17. Error 0x0113/401: REALM, NONCE; новый ID и USERNAME/MESSAGE-INTEGRITY.', 'Client.request. 401 и 438 проверены unit; подписанный ответ проверяется HMAC.'),
 ('Два relay', 'Success 0x0103: XOR-RELAYED-ADDRESS и LIFETIME. Mapped адрес не используется как relay.', 'Client.allocate, cli.main; relay IP/диапазон и различие адресов обязательны.'),
 ('Permissions', 'На каждой allocation CreatePermission request 0x0008, XOR-PEER-ADDRESS=relay другой.', 'Client.permission. permission действует на IP; порт дополнительно проверяется приложением.'),
 ('A → B', 'Send indication 0x0016: XOR-PEER-ADDRESS, DATA. На B Data indication 0x0017.', 'Client.send_data/data. RLQ1 + run ID + cycle/seq + secrets.token_bytes.'),
 ('B → A', 'B отправляет неизменные байты Send indication через свой relay; A получает Data indication.', 'cli.echo. Только B отвечает; seen_b предотвращает повторный echo запроса.'),
 ('Проверка', 'A сравнивает ID, длину и все байты; RTT по time.monotonic.', 'classify, echo. verified / timeout / mismatch / duplicate / foreign раздельно.'),
 ('Refresh', 'Request 0x0004 / success 0x0104, LIFETIME>0 на A/B в середине серии.', 'Client.refresh читает фактический lifetime ответа.'),
 ('Удаление и повтор', 'Refresh(LIFETIME=0); ACK нуля или аутентифицированный 437 подтверждает отсутствие allocation.', 'finally в main; новые UDP-сокеты следующего цикла. Без ACK — unknown и остановка.')])
p('В начале payload записаны маркер RLQ1, случайный ID запуска, номер цикла и номер пакета. По ним A отличает ожидаемый ответ от старого или чужого. B отвечает на каждый запрос один раз. A сравнивает ответ и больше его не пересылает, поэтому бесконечного echo не возникает.')
p('Transaction retry сохраняет ID; retry после 401/438 получает новый ID. Один повтор 438. Учебный UDP-профиль: 3 отправки, RTO 0.5/1/2 с; не полные 7 отправок RFC. Echo deadline 1.5 с, ограниченный общим deadline.')
p('В reports/churn-1.json есть 50 проверенных payload, 20 permissions, 20 Refresh и 20 подтверждений удаления. Allocate вернул lifetime=60 с, а Refresh — 600 с. Программа сохраняет фактический ответ сервера.')

page('B2. Приёмка и негативные проверки')
p('Пройдены 24 unit-теста: 21 для протокола и CLI, 3 для очистки Docker-контейнеров. Лог — reports/unit.log. Для передачи через relay дополнительно выполнены реальные Docker-прогоны, указанные ниже.')
table(['Сценарий', 'Ожидание', 'Тест / фактический статус'], [
 ('STUN/TLV/XOR/ID', 'Обрезанные пакеты отклоняются; ID/method/class коррелируются.', 'StunTests и test_correlation_ignores_wrong_id_and_method: PASS.'),
 ('401/438/integrity', 'Новый ID на auth, HMAC проверен; второй 438 завершает запрос.', 'TransactionTests; независимый RFC 5769 §2.2 fixture: PASS.'),
 ('Два клиента/relay', 'Разные source ports и relay transport addresses.', 'PASS: smoke.json; разные local/relay в events allocated.'),
 ('Две permissions', 'Каждая allocation разрешает relay другой.', 'PASS: unit и smoke; churn.json содержит 20 permissions.'),
 ('10+ payload', 'Все byte-to-byte совпадают; churn даёт 50.', 'PASS локально: churn.json, 50/50 verified. Job verify на GitHub тоже прошёл успешно.'),
 ('Порча/чужой ID/duplicate', 'mismatch / foreign / duplicate отдельно; verified не растёт.', 'EchoTests.test_byte_comparison_id_and_duplicates: PASS.'),
 ('Нет permission / peer', 'Без permission B не получает; неверный peer отклоняется.', 'PASS: negative.json, passed=true, cleanup_unconfirmed=0. Unit target/peer также пройден.'),
 ('Refresh и lifetime', 'Читается фактический положительный lifetime A/B.', 'PASS: 20 refreshed в churn.json, серверный lifetime=600 с; Allocate=60 с.'),
 ('10 циклов cleanup', '20 создано и 20 удалено, unknown=0; иначе остановка.', 'PASS: churn.json — 10 циклов, 20 allocations/20 delete, unknown=0.'),
 ('Лимиты и target', 'Публичный адрес, rate>20, budget и UDP>1200 отклоняются.', 'SafetyTests: PASS; cleanup reserve и запрет catch-up проверены.'),
 ('Ctrl+C/timeout', 'Новые операции прекращены; cleanup ≤10 с, без секретов.', 'PASS: stop.json — 2/2 echo, 1 cancelled cycle, 2 delete ACK; exit=1 ожидаем. Реальный SIGINT отдельно не проверялся.')])
p('Связь требований с проверками: R1 — help/dry-run и SafetyTests; R2 — StunTests; R3 — TransactionTests; R4 — permissions и negative.json; R5 — EchoTests и relay-прогоны; R6 — churn и stop; R7 — сборка, JSON и проверка распакованного пакета. Job verify успешно выполнен на b570385. Предоставленный запуск: https://github.com/toximu/relay-lab/actions/runs/50268563509. Скриншот — docs/evidence/ci-success.png; данные — reports/ci-success.json.')
p('Свежие измерения сохранены в stable-1…3.json, churn-1…3.json и stop.json. Сводка — reports/metrics.csv. Файл local-validation-2026-12-17.json относится к первой проверке, когда Docker ещё был недоступен из среды Codex.')

page('C. Сборка, CI и запускаемый пакет')
table(['Поле', 'Ответ / команда'], [
 ('Чистая сборка', 'python3 -m unittest discover -s tests -v; python3 scripts/build.py. Нужен CPython 3.13.9; pip/IDE не требуются.'),
 ('Версии', 'CLI 1.0.0; Python 3.13.9; coturn/coturn:4.6.3; Python base 3.13.9-slim. Сторонних Python-пакетов нет; wrapper заменяет scripts/build.py.'),
 ('Pipeline', 'GitHub Actions на Ubuntu 24.04: unit → build → распакованный пакет → Docker smoke → churn → upload. Успешный запуск b570385: 1 мин 44 с, 2 артефакта. Release выполняется по тегу после verify.'),
 ('Smoke', '2 цикла × 3 echo, assertions JSON и no-permission negative. Запуск из распакованного пакета в новой папке CI.'),
 ('Длительные профили', 'workflow_dispatch experiments=true: P1×3, P2×3, P3; warm-up перед каждым. Только последовательно.'),
 ('Пакет', 'dist/relaylab-v1.0.zip: relaylab.pyz, README, LICENSE/THIRD_PARTY, Compose, Dockerfile, launcher scripts. Пакет выполняет код без сборки исходников.'),
 ('Тег/commit/URL', 'Репозиторий: github.com/toximu/relay-lab; CLI 1.0.0. CI успешно проверил b570385. Тег v1.0 опубликован: https://github.com/toximu/relay-lab/releases/tag/v1.0. Скачивание, SHA-256 и Docker churn проверены: 10/10 циклов, 50/50 echo; стенд удалён.'),
 ('Хранение', 'CI artifacts retention-days=90, с учётом политики репозитория. Release хранится до удаления владельцем; минимум 30 дней нужно обеспечить после публикации.')])
checksum = (root / 'dist/SHA256SUMS').read_text().split()[0]
p(f'Проверка скачанного пакета заняла {downloaded["observation_s"]:.3f} с; p50/p95 = {downloaded["p50_ms"]:.3f}/{downloaded["p95_ms"]:.3f} мс, goodput = {downloaded["verified_goodput_Bps"]:.3f} Б/с. Docker подтвердил удаление контейнера coturn и сети release-check_lab.')
p('SHA-256 скачанного выпуска v1.0:', 'Bold')
p(checksum, 'Small')
table(['Проверка пакета', 'Команда / статус'], [
 ('Новая папка + checksum', 'sha256sum --check SHA256SUMS; python3 -m zipfile -e relaylab-v1.0.zip relaylab-release. Файлы из Release v1.0 скачаны в Downloads и скопированы в release-check. SHA256SUMS совпал с вычисленным SHA-256; архив распакован в новую папку.'),
 ('Help и dry-run', 'python3 relaylab.pyz --help; python3 relaylab.pyz --dry-run. PASS для скачанного и распакованного выпуска; результат reports/download-validation.json.'),
 ('Локальный coturn и echo', 'Из папки release-check выполнено python3 scripts/lab.py churn. PASS: 10/10 циклов, 50/50 echo, cleanup_unconfirmed=0. Сборка исходников CLI не выполнялась.'),
 ('Refresh/churn/JSON', 'Фактический результат: reports/downloaded-churn.json — 10 циклов, 50 проверенных echo, 20 подтверждённых удалений, unknown=0; 220 UDP-отправок.'),
 ('Секреты', 'В скачанном архиве нет .env; пароль генерируется после распаковки. Код CLI совпал с проверенным исходником.')])

page('D1. Эксперименты и метрики')
p('Стенд: Docker coturn 4.6.3, digest в reports/images.json; Python 3.13.9, Linux 6.17.10, glibc 2.41, amd64. CPU локального хоста: AMD Ryzen 7 7840HS. Локальные прогоны не записывали SHA; последующая проверка CI выполнена на b570385.')
p('Размер каждого payload — 256 Б. Перед каждым измерением был отдельный короткий прогрев. Скрипт summarize_reports.py сверяет число исходов echo, уникальность ID, объём данных, процентили и подтверждения удаления.')
table(['Профиль / повторы', 'Cycles; allocations created/deleted/unknown; echo', 'p50/p95; goodput по повторам'], [
 ('P1 stable ×3 — пройден', 'В каждом: 1 цикл; 2/2/0; echo 50/50/0/0 (sent/verified/timeout/mismatch); 12 800 Б; 112 UDP; n=50.', profile_metrics('stable')),
 ('P2 churn ×3 — пройден', 'В каждом: 10 циклов; 20/20/0; echo 50/50/0/0; 12 800 Б; 220 UDP; n=50.', profile_metrics('churn')),
 ('P3 stop ×1 — пройден', f'1 started / 1 cancelled; 2/2/0 allocations; echo 2/2/0/0; 512 Б; 14 UDP; {stop["observation_s"]:.3f} с.', f'{stop["p50_ms"]:.3f}/{stop["p95_ms"]:.3f} мс; n=2; {stop["verified_goodput_Bps"]:.3f} Б/с. Остановка после двух echo.')])
p(f'P1: время прогона {span(stable, 'observation_s')} с, средний goodput {mean_stable:.3f} Б/с. P2: {span(churn, 'observation_s')} с и {mean_churn:.3f} Б/с. Во всех шести прогонах проверены 50 из 50 echo; timeout, mismatch и duplicate равны нулю.')
p(f'При churn goodput оказался ниже на {(1 - mean_churn / mean_stable) * 100:.1f}%. Число исходящих UDP-датаграмм выросло со 112 до 220 из-за повторных Allocate, permissions, Refresh и delete. Задержка echo почти не изменилась: около 201 мс. В неё входит ожидание общего limiter перед ответом B, поэтому это не чистая задержка сети.')
p('Goodput считается как проверенные байты / полное время прогона с setup и cleanup. p50/p95 рассчитаны методом nearest rank отдельно для каждого повтора, по 50 проверенным echo. Время измеряется монотонными часами. Из этих результатов нельзя сделать вывод о пределе производительности coturn: действует ограничитель 5 отправок/с, CPU и очереди сервера не измерялись.')
p(f'Средняя частота в отчётах: stable {span(stable, 'actual_rate')}, churn {span(churn, 'actual_rate')} датаграмм/с. Число отправок делится на интервал от первой до последней. В нём n−1 промежутков для n отправок, поэтому оценка немного выше 5/с. Ограничитель выдерживает между отправками не менее 0.2 с.')
p(f'В P3 после двух echo выставлен stop-флаг. Цикл отмечен cancelled, обе allocations удалены; весь прогон занял {stop['observation_s']:.3f} с. Значения cycles=0/1, ok=false и код завершения 1 здесь ожидаемы. Отдельная проверка сигнала ОС Ctrl+C не выполнялась.')

page('D2–D3. CR-03 и расчёт по заданным данным')
p('D2. Влияние CR-03', 'Heading')
p('CR-03 сделал передачу данных и регулярный churn обязательными. Для этого понадобились два клиента в одном процессе, обмен relay-адресами и permissions в обе стороны. Проверка Allocate сама по себе больше не показывает, доставляются ли payload.')
p('В плане v0.1 отвечает за стенд, два сокета и авторизацию. В v0.2 добавлены A → B → A и проверки неверного payload, ID и повторов. В v1.0 входят 10 циклов, Refresh/Delete, JSON, пакет и CI. Это позволяет проверять результат каждого этапа отдельно.')
p('Для запусков выбран свой coturn в закрытой сети Docker. Параметры CLI задаются через argparse, пароль — через env. В работу не входят WebRTC/ICE, SCTP, браузерный интерфейс, IPv6 и TURN по TCP/TLS/DTLS.')
p('D3. Расчёт: только данные из задания', 'Heading')
table(['Показатель', 'Формула / значение'], [
 ('Баланс попыток', '50 = 47 verified + 2 timeout + 1 mismatch. Все 50 исходов учтены.'),
 ('Verified rate', '47 / 50 ×100% = 94%.'),
 ('Timeout / mismatch', '2 / 50 ×100% = 4%; 1 / 50 ×100% = 2%.'),
 ('Проверено bytes', '47 ×256 = 12 032 байта; отправлено полезных данных 50 ×256 = 12 800 байт.'),
 ('Фактический UDP rate', '130 /15 = 8.6667 ≈8.67 клиентских датаграмм/с. Включает control и retries, это не 50/15.'),
 ('Verified goodput', '12 032 /15 = 802.1333 ≈802.13 Б/с, или 6 417.07 бит/с полезных проверенных данных.'),
 ('p50 (nearest rank)', 'n=20, значения 1…20 мс; rank=ceil(0.50×20)=10 →10 мс.'),
 ('p95 (nearest rank)', 'rank=ceil(0.95×20)=19 →19 мс. Процентили рассчитаны по 20 измерениям, не по всем 47 verified.')])
p('Echo timeout не равен packet loss: запрос или ответ мог задержаться, не пройти permission, попасть на неверный relay или не обработаться клиентом до deadline. Для локализации нужны логи A/B и coturn с ID/временем и захват UDP; один счётчик timeout не определяет потерянный участок.')
p('Поиск resource leak: сравнить allocations_created/deleted/unknown и lifetime, повторить одинаковые серии, затем проверить серверное число allocations/UDP relay sockets после подтверждённых delete и после истечения lifetime. Рост клиентского счётчика сам по себе не доказывает серверную утечку.')

page('E. Рефлексия и самопроверка')
p('Какой тест изменил решение?', 'Heading')
p('На реальном стенде обмен A → B → A прошёл без изменений кода передачи данных. Неожиданным оказался lifetime: сервер ответил 600 с на Refresh при запрошенных 60 с. Поэтому для диагностики используется значение ответа, а не число из запроса.')
p('Повторный запуск выявил и проблему стенда: фиксированный адрес CLI оказался занят. Его заменили на автоматическую выдачу адреса Docker. В сети осталась запись уже удалённого контейнера; её удалось отключить через network disconnect -f, затем удалить сеть. После этого серия экспериментов была повторена.')
p('Как подтверждается удаление allocations?', 'Heading')
p('Удаление выполняется Refresh(0) на том же сокете. Подписанный ответ с нулевым lifetime или ошибкой 437 подтверждает отсутствие allocation. Если ответа нет, программа пишет cleanup_unconfirmed и последний lifetime, затем не начинает следующую пару.')
p(f'В основной серии P1/P2/P3 получены подтверждения всех 68 удалений; cleanup_unconfirmed=0. Это свидетельство со стороны клиента. Последний сохранённый серверный счётчик равен {validation["server_log_last_allocation_count"]}, а отдельного снимка после удаления нет, поэтому поле server_remainder_verified оставлено false. Общий вывод об отсутствии утечек требует серверных наблюдений в течение нескольких серий.')
p('Вклад и использование ИИ', 'Heading')
p('Дополнительно скачанный выпуск проверен на новой паре контейнеров: 20/20 delete ACK, unknown=0. Вывод Docker подтверждает удаление release-check-coturn-1 и release-check_lab. Это подтверждает завершение данного стенда, но не заменяет длительного наблюдения серверных метрик.')
p('Личный вклад: запуск Docker-стенда, повторные прогоны, сохранение результатов и разбор ошибок запуска. При подготовке кода, тестов и пояснений использовался ИИ. Результаты проверены запуском на локальном стенде.')
p('Сторонних Python-пакетов нет. Код проекта — MIT; Python — PSF; coturn — BSD-3-Clause. Сервер загружается отдельным Docker-образом.')
p('Самопроверка и следующая проверка', 'Heading')
table(['Проверка', 'Состояние'], [
 ('CLI/help/dry-run, сборка', 'Проверены локально и в распакованном ZIP.'),
 ('STUN/auth/limiter/echo logic', '24 unit-теста пройдены. Это не интеграционная проверка.'),
 ('Реальный relay и churn', 'PASS: smoke 6/6, churn 50/50; отсутствие permission проверено negative.json.'),
 ('P1/P2/P3 и серверные ресурсы', 'Серия завершена: 300/300 echo в P1/P2, 2/2 в P3, 68 подтверждений удаления. Независимый снимок серверного остатка не сделан.'),
 ('Репозиторий, теги и release', 'Репозиторий загружен, verify успешен на b570385. Выпуск v1.0 опубликован: https://github.com/toximu/relay-lab/releases/tag/v1.0. Скачанный ZIP, SHA-256, help/dry-run и Docker churn проверены; 50/50 echo и 20 удалений подтверждены.'),
 ('Следующий шаг', 'Заполнить имя и группу, сохранить PDF и загрузить итоговый отчёт с reports в репозиторий. Тег v1.0 уже опубликован.')])
p('Перед сдачей остаётся заполнить имя и группу и сохранить PDF. Исходные данные находятся в reports и в отдельном архиве RelayLab-reports.zip.')

page('Приложение. Проверяемые команды и свидетельства')
p('1. Локальная сборка и проверка', 'Heading')
p('python3 -m unittest discover -s tests -v\npython3 scripts/build.py\npython3 scripts/validate_local.py')
p('Результат: reports/unit.log, reports/local-validation.json, dist/relaylab-v1.0.zip и dist/SHA256SUMS. Локальные help/dry-run и неверный rate проверены через распакованный архив в новой временной папке.')
p('2. Стенд и измерения', 'Heading')
p('python3 scripts/lab.py smoke\npython3 scripts/lab.py churn\npython3 scripts/lab.py experiments')
p('Smoke проверяет две пары и шесть echo, затем no-permission. Churn проверяет 10 циклов ×5 echo. Experiments сохраняет stable-1…3.json, churn-1…3.json, stop.json, отдельные warm-up отчёты, images.json и coturn.log. Scripts возвращают ошибку при неподтверждённом cleanup.')
p('3. Проверка дистрибутива', 'Heading')
p('sha256sum --check SHA256SUMS\npython3 -m zipfile -e relaylab-v1.0.zip relaylab-release\ncd relaylab-release\npython3 relaylab.pyz --help\npython3 relaylab.pyz --dry-run\npython3 scripts/lab.py churn')
p('В GitHub Actions эта последовательность выполняется после build. Опубликованный выпуск: https://github.com/toximu/relay-lab/releases/tag/v1.0. Скачивание, SHA-256, help/dry-run и Docker churn проверены. Фактический отчёт — reports/downloaded-churn.json; контейнер и сеть стенда удалены.')
p('4. Файлы для проверки', 'Heading')
table(['Файл', 'Что подтверждает'], [
 ('relaylab/stun.py', 'Header/TLV/XOR, HMAC-SHA1, fingerprint, ошибки.'),
 ('relaylab/client.py', 'Один limiter, отдельные сокеты, auth, permissions, Send/Data, Refresh.'),
 ('relaylab/cli.py', 'Два клиента, payload/echo, churn, отмена, JSON/метрики.'),
 ('tests/test_relaylab.py; test_lab.py', '24 unit-теста: протокол/CLI и очистка остановленных Docker-контейнеров.'),
 ('docker-compose.yml; docker/', 'Internal сеть, конкретные IP, coturn ACL/quota/relay range.'),
 ('.github/workflows/ci.yml', 'Build/test/package, изолированный smoke/churn, artifacts и release.')])
p('Источники: RFC 8489 — https://www.rfc-editor.org/rfc/rfc8489.html; RFC 8656 — https://www.rfc-editor.org/rfc/rfc8656.html; RFC 5769 §2.2 — https://www.rfc-editor.org/rfc/rfc5769.html#section-2.2; coturn configuration — https://github.com/coturn/coturn/blob/4.6.3/README.turnserver', 'Small')

xml = '''<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.text">
<office:styles>
<style:default-style style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.16cm" fo:line-height="110%"/><style:text-properties style:font-name="Carlito" fo:font-family="Carlito" fo:font-size="10pt" fo:language="ru" fo:country="RU"/></style:default-style>
<style:style style:name="Body" style:family="paragraph"/>
<style:style style:name="Small" style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.08cm"/><style:text-properties fo:font-size="9pt"/></style:style>
<style:style style:name="Bold" style:family="paragraph"><style:text-properties fo:font-weight="bold" fo:font-size="9pt"/></style:style>
<style:style style:name="Title" style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.3cm"/><style:text-properties fo:font-size="18pt" fo:font-weight="bold"/></style:style>
<style:style style:name="PageTitle" style:family="paragraph" style:parent-style-name="Title"><style:paragraph-properties fo:break-before="page"/></style:style>
<style:style style:name="Heading" style:family="paragraph"><style:paragraph-properties fo:margin-top="0.25cm" fo:keep-with-next="always"/><style:text-properties fo:font-size="12pt" fo:font-weight="bold"/></style:style>
</office:styles>
<office:automatic-styles>
<style:page-layout style:name="Layout"><style:page-layout-properties fo:page-width="21cm" fo:page-height="29.7cm" fo:margin-top="1.6cm" fo:margin-bottom="1.5cm" fo:margin-left="1.7cm" fo:margin-right="1.7cm"/></style:page-layout>
<style:style style:name="Table" style:family="table"><style:table-properties table:align="margins" style:width="17.6cm"/></style:style>
<style:style style:name="Column" style:family="table-column"><style:table-column-properties style:rel-column-width="1*"/></style:style>
<style:style style:name="Cell" style:family="table-cell"><style:table-cell-properties fo:border="0.5pt solid #bbbbbb" fo:padding="0.10cm"/></style:style>
</office:automatic-styles>
<office:master-styles><style:master-page style:name="Standard" style:page-layout-name="Layout"><style:footer><text:p>RelayLab · 18.12.2026 · <text:page-number/></text:p></style:footer></style:master-page></office:master-styles>
<office:body><office:text>'''
xml += ''.join(parts) + '</office:text></office:body></office:document>'
(root / 'docs/RelayLab-report.fodt').write_text(xml, encoding='utf-8')
print('Created docs/RelayLab-report.fodt')
