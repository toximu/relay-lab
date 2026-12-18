Код CLI не использует сторонних Python-пакетов. Нужен CPython 3.13.9 (PSF License).
Собственный учебный поднабор STUN/TURN: IPv4, UDP, long-term HMAC-SHA1;
это не полная реализация RFC 8489/8656. Код проекта — MIT (LICENSE).
Отдельный сервер coturn/coturn:4.6.3 — BSD-3-Clause;
исходники и лицензия: https://github.com/coturn/coturn/tree/4.6.3.
Контейнер Python: python:3.13.9-slim, Python Software Foundation License;
системные пакеты образов имеют собственные лицензии.
Docker-образы не включены в ZIP и загружаются отдельно.
Определения протокола сверены с RFC, код RFC не копировался.
