# Lab 3: обробка даних з IoT-датчиків на serverless

Емулятор датчиків надсилає вимірювання через REST у чергу Azure Service Bus.
Azure Functions обробляють повідомлення з черги і зберігають результати в PostgreSQL,
окремий REST-запит повертає історію вимірювань. Усі обчислення в хмарі виконують
функції на **Flex Consumption**, які запускаються подіями й оплачуються за виклик.
Постійно запущених контейнерів немає.

## Публічна адреса

| | |
|---|---|
| Приймач | `POST https://func-iot-xfk99.azurewebsites.net/telemetry` |
| Історія | `GET https://func-iot-xfk99.azurewebsites.net/sensors/{sensor_id}/history?from=&to=&limit=` |
| Статистика бази | `GET https://func-iot-xfk99.azurewebsites.net/stats` |

Усі запити потребують заголовка `x-api-key`. Ключ: `terraform -chdir=lab3/terraform output -raw ingest_api_key`.

> Адреса працює, поки інфраструктура не видалена (`terraform destroy`).

## Архітектура

```
emulator ──POST──► ingest (HTTP) ──► Service Bus Basic "telemetry" ──► process_measurement ──► PostgreSQL B1ms
                    202 / 400                 3 спроби → dead-letter     диспетчер за sensor_type   (приватна мережа)
curl ──GET /sensors/{id}/history──► sensor_history ─────────────────────────────────────────────────────┘
```

Докладно: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

| Завдання | Документ |
|---|---|
| 1. Емулятор датчиків | [emulator/README.md](emulator/README.md) |
| 2. Приймання в чергу | [docs/INGEST.md](docs/INGEST.md) |
| 3. Обробка функціями | [docs/PROCESSING.md](docs/PROCESSING.md) |
| 4. Збереження і історія | [docs/DATA.md](docs/DATA.md) |
| Підготовка до захисту | [docs/DEFENSE.md](docs/DEFENSE.md) |

## Структура

```
lab3/
├── emulator/            емулятор: emulator.py, sensors.toml, Dockerfile, dev_receiver.py
├── functions/           Azure Functions (Python 3.13, модель v2)
│   ├── function_app.py  ingest, process_measurement, sensor_history, stats
│   ├── host.json        маршрути без /api, Service Bus, sampling
│   ├── telemetry/       validation.py, processing.py, db.py, schema.sql
│   └── tests/           юніт-тести валідації і обробки
├── terraform/           уся інфраструктура Lab 3 (state: lab3.tfstate)
└── docs/                документи за завданнями
```

Деплой коду: [`.github/workflows/lab3-functions.yml`](../.github/workflows/lab3-functions.yml)
(push у `lab3/functions/**` → тести → публікація через OIDC).

## Розгортання

```bash
# 1. Інфраструктура
cd lab3/terraform
cp terraform.tfvars.example terraform.tfvars   # вписати subscription_id
terraform init
terraform apply

# 2. Код функцій: push у main (GitHub Actions) або вручну
cd ../functions
zip -qr /tmp/functions.zip . -x '.venv/*' 'tests/*' '__pycache__/*'
az functionapp deployment source config-zip -g rg-iot -n "$(terraform -chdir=../terraform output -raw function_app_name)" \
  --src /tmp/functions.zip --build-remote true

# 3. Демо: емулятор на 7 хвилин
cd ../emulator
export INGEST_URL=$(terraform -chdir=../terraform output -raw ingest_url)
export INGEST_API_KEY=$(terraform -chdir=../terraform output -raw ingest_api_key)
DURATION_S=420 python emulator.py

# 4. Перевірка
curl -s -H "x-api-key: $INGEST_API_KEY" "${INGEST_URL%/telemetry}/stats"
curl -s -H "x-api-key: $INGEST_API_KEY" "${INGEST_URL%/telemetry}/sensors/temp-lviv-01/history?limit=5"
```

Після захисту: `terraform -chdir=lab3/terraform destroy`.

## Вартість

| Ресурс | Тариф | $/добу |
|---|---|---|
| PostgreSQL Flexible B1ms, 32 ГБ | free tier 12 міс. (750 год + 32 ГБ); без нього $0.0199/год | 0 (без free tier ≈ 0.62) |
| Private DNS zone | $0.50 на місяць | ≈ 0.017 |
| Function App Flex Consumption | за виконання; 250 тис. виконань і 100 тис. GB-s на місяць безкоштовно; у простої 0 | 0 |
| Service Bus Basic | $0.05 за 1 млн операцій | ≈ 0 |
| Storage Standard LRS | за обсяг і операції | < 0.01 |
| Log Analytics + App Insights | 5 ГБ на місяць безкоштовно, денний ліміт 0.15 ГБ | 0 |
| VNet, підмережі, NSG | безкоштовно | 0 |
| **Разом** | | **≈ 0.02-0.03** (без free tier бази ≈ 0.65) |

Демо на 7 хвилин (12 723 повідомлення) повністю вмістилося в безкоштовний обсяг. Розрахунок
вартості 1 млн повідомлень: [docs/DEFENSE.md](docs/DEFENSE.md#6-як-формується-вартість-функції-вартість-обробки-1-млн-повідомлень).
