# Lab 3, завдання 2: приймання даних у чергу

Код: функція `ingest` у [`functions/function_app.py`](../functions/function_app.py),
схема і валідація в [`functions/telemetry/validation.py`](../functions/telemetry/validation.py).
Terraform: [`servicebus.tf`](../terraform/servicebus.tf), [`functions.tf`](../terraform/functions.tf).

## Як це влаштовано

```
emulator ──POST /telemetry──► ingest (HTTP trigger) ──output binding──► Service Bus queue "telemetry"
          ◄── 202 {"id": ...}         │
          ◄── 400 {"details": [...]}  └─ 401, якщо x-api-key відсутній або хибний
```

- **Приймач:** Azure Function з HTTP-тригером на Flex Consumption (варіант, рекомендований
  довідкою для Azure). Маршрут `POST /telemetry` (префікс `/api` вимкнено в `host.json`).
- **Черга:** Azure Service Bus, тариф **Basic**, черга `telemetry`, `max_delivery_count = 3`,
  `lock_duration = 30 с`, TTL повідомлення 1 доба.
- **Без ключів до черги.** SAS-ключі namespace вимкнені (`local_auth_enabled = false`).
  Функція підключається своєю managed identity (`ServiceBusConnection__fullyQualifiedNamespace`),
  яка має роль *Azure Service Bus Data Sender* лише на цій черзі.
- **Ключ API** (`INGEST_API_KEY`) генерує Terraform (`random_password`), він лежить лише в
  remote state і в налаштуваннях function app. Порівняння через `hmac.compare_digest`
  (постійний час, без витоку через таймінг).

## Схема повідомлення

| Поле | Тип | Правила |
|---|---|---|
| `sensor_id` | рядок | обов'язкове, 1..64 символи `[A-Za-z0-9._-]` |
| `sensor_type` | рядок | одне з `temperature`, `humidity`, `light` |
| `value` | число | обов'язкове, скінченне (не `NaN`, не `true`/`false`) |
| `unit` | рядок | має відповідати типу: `temperature` → `C` або `F`, `humidity` → `%`, `light` → `lx` |
| `location` | об'єкт | `lat` число в -90..90, `lon` число в -180..180 |
| `measured_at` | рядок | ISO 8601 з явним UTC (`Z` або `+00:00`), не пізніше ніж 5 хв у майбутньому |

Тіло більше 4 КБ відхиляється. Приймач повертає **усі** знайдені помилки одразу, а не першу.

## Відповіді

| Код | Коли | Тіло |
|---|---|---|
| `202 Accepted` | повідомлення в черзі | `{"id": "<uuid>", "status": "accepted"}` |
| `400 Bad Request` | не JSON або порушена схема | `{"error": "validation failed", "details": [...]}` |
| `401 Unauthorized` | немає або хибний `x-api-key` | `{"error": "invalid or missing x-api-key"}` |
| `5xx` | черга недоступна | емулятор повторює запит (до 2 разів) |

`id` це ідентифікатор, який приймач кладе в конверт повідомлення (`message_id`), а
обробник зберігає в базі. За ним запит можна відстежити від відповіді 202 до рядка в таблиці.

У черзі лежить конверт:

```json
{
  "message_id": "4a6f...e1",
  "received_at": "2026-12-17T21:05:03.150+00:00",
  "data": { "sensor_id": "temp-lviv-01", "sensor_type": "temperature", "value": 21.37, "...": "..." }
}
```

## Приклад запиту

```bash
URL=$(terraform -chdir=lab3/terraform output -raw ingest_url)
KEY=$(terraform -chdir=lab3/terraform output -raw ingest_api_key)

curl -i -X POST "$URL" \
  -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"sensor_id":"temp-lviv-01","sensor_type":"temperature","value":21.4,"unit":"C",
       "location":{"lat":49.8397,"lon":24.0297},"measured_at":"'$(date -u +%Y-%m-%dT%H:%M:%S.000Z)'"}'
```

Реальні відповіді з Azure (17.12.2026):

```text
# валідний запит
{"id": "aaaf62d1-3430-4f63-b570-94f5fffa7dd3", "status": "accepted"}            HTTP 202, 0.25 с (перший після простою 6 с, холодний старт)

# sensor_type "pressure", value "hot", location {"lat": 95}, measured_at "2026-12-17 10:00"
{"error": "validation failed", "details": [
  "sensor_type: must be one of ['humidity', 'light', 'temperature']",
  "value: required finite number",
  "location.lat: number in -90..90",
  "location.lon: number in -180..180",
  "measured_at: must be in UTC (suffix Z or +00:00)"]}                            HTTP 400

# x-api-key: wrong
{"error": "invalid or missing x-api-key"}                                       HTTP 401
```

У демо (7 хв, 3 датчики по 100 мс) приймач відповів **12 723** рази `202`, **0** помилок,
у середньому **40.8 мс** на виконання функції (p95 89.8 мс).

## Чому приймач не обробляє дані сам, а лише складає їх у чергу

1. **Швидка і стабільна відповідь.** Приймач лише перевіряє і ставить у чергу, тому відповідає
   за мілісекунди незалежно від того, наскільки повільна обробка або база. Датчик не чекає.
2. **Буфер на піки.** Якщо датчики раптом надсилають у 10 разів більше, повідомлення
   накопичуються в черзі, а обробник розбирає їх у своєму темпі. Без черги пік прийшов би
   прямо в базу, а B1ms тримає лише близько 50 з'єднань.
3. **Стійкість до збоїв.** Якщо база або обробник тимчасово недоступні, дані не губляться:
   вони чекають у черзі (до 1 доби) і доставляються повторно. Повідомлення, яке не вдалося
   обробити 3 рази, переходить у dead-letter, а не блокує решту.
4. **Незалежне масштабування.** Приймання і обробка масштабуються окремо: Flex Consumption
   має окремі групи інстансів для HTTP-функцій і для тригера Service Bus.
5. **Розділення відповідальності.** Зміна логіки обробки (нові правила аномалій, нова таблиця)
   не чіпає публічний контракт приймача, і навпаки.
