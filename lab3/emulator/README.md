# Емулятор датчиків

Емулює три датчики різного типу. Кожен надсилає кожне вимірювання окремим запитом
`POST` з JSON на адресу приймача:

| Ідентифікатор   | Тип           | Параметр             | Одиниця |
|-----------------|---------------|----------------------|---------|
| `temp-lviv-01`  | `temperature` | температура повітря  | `C`     |
| `hum-lviv-01`   | `humidity`    | відносна вологість   | `%`     |
| `light-lviv-01` | `light`       | освітленість         | `lx`    |

Приклад повідомлення:

```json
{
  "sensor_id": "temp-lviv-01",
  "sensor_type": "temperature",
  "value": 21.37,
  "unit": "C",
  "location": {"lat": 49.8397, "lon": 24.0297},
  "measured_at": "2026-12-17T21:05:03.123Z"
}
```

Значення змінюються випадковим блуканням у межах фізичного діапазону пристрою. Невелика
частка вимірювань (`ANOMALY_RATE`) це навмисні стрибки, щоб функції обробки було що
позначити як аномалію. Час вимірювання строго зростає для кожного датчика (мілісекунди),
тож пара `(sensor_id, measured_at)` однозначно визначає вимірювання.

## Конфігурація

Датчики описані в [`sensors.toml`](sensors.toml): ідентифікатор, тип, одиниця, координати
і `interval_ms`, пауза між двома вимірюваннями цього датчика. Інтервал має бути в межах
**20..100 мс** (за замовчуванням 100 мс), інакше емулятор не запускається.

Адреса і ключ задаються лише змінними середовища, тому ніколи не потрапляють у git:

| Змінна            | За замовчуванням | Зміст                                                    |
|-------------------|------------------|----------------------------------------------------------|
| `INGEST_URL`      | обов'язкова      | адреса приймача, напр. `https://<app>.azurewebsites.net/telemetry` |
| `INGEST_API_KEY`  | обов'язкова      | значення заголовка `x-api-key`                           |
| `DURATION_S`      | `0`              | зупинитися через N секунд (`0` = до Ctrl+C)              |
| `LOG_EVERY_S`     | `5`              | як часто писати лічильники в журнал                      |
| `ANOMALY_RATE`    | `0.005`          | частка стрибків                                          |
| `DUPLICATE_RATE`  | `0`              | частка вимірювань, надісланих двічі (перевірка ідемпотентності) |
| `MAX_RETRIES`     | `2`              | повтори при мережевих помилках, 429 і 5xx                |
| `MAX_IN_FLIGHT`   | `20`             | паралельних запитів на датчик, після чого він чекає      |
| `SENSORS_CONFIG`  | `sensors.toml`   | шлях до іншого файлу датчиків                            |

## Журнал

Кожні `LOG_EVERY_S` секунд:

```
elapsed=30s accepted=908 errors=0 retries=0 dup_sent=9 rate=30.3/s
```

У кінці (за таймером або Ctrl+C) підсумок:

```
SUMMARY {"elapsed_s": 420.1, "accepted": 12723, "accepted_unique": 12600, "duplicates_sent": 123, "errors": 0, "retries": 0, "statuses": {"202": 12723}}
```

`accepted` це кількість відповідей 2xx (разом із дублікатами), `errors` це запити, які
не вдалися навіть після повторів. `accepted_unique` означає, скільки різних вимірювань
прийняв приймач, тобто скільки рядків має з'явитися в базі.

## Запуск локально

```bash
cd lab3/emulator
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt

# без хмари: локальний приймач-заглушка
INGEST_API_KEY=dev-key .venv/bin/python dev_receiver.py &
INGEST_URL=http://127.0.0.1:8080/telemetry INGEST_API_KEY=dev-key DURATION_S=30 \
  .venv/bin/python emulator.py

# в Azure (значення з terraform output у lab3/terraform)
export INGEST_URL=$(terraform -chdir=../terraform output -raw ingest_url)
export INGEST_API_KEY=$(terraform -chdir=../terraform output -raw ingest_api_key)
DURATION_S=420 .venv/bin/python emulator.py
```

Перевірено локально: за інтервалу 20 мс 150 повідомлень/с, за 100 мс рівно 30 повідомлень/с,
0 помилок, `accepted_unique` збігається з кількістю унікальних вимірювань у приймачі.

## Запуск у Docker

```bash
docker build -t lab3-emulator .
docker run --rm -e INGEST_URL -e INGEST_API_KEY -e DURATION_S=420 lab3-emulator
```

Образ на `python:3.13-slim` (≈ 210 МБ) працює від користувача `nobody`, секретів у
ньому немає. Щоб із контейнера дістатися до локального `dev_receiver.py`, запустіть
його з `HOST=0.0.0.0` і використайте `INGEST_URL=http://host.docker.internal:8080/telemetry`.
