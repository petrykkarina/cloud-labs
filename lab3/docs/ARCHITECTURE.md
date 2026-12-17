# Lab 3: архітектура конвеєра

```
 Емулятор (локально / Docker)                  Azure, rg-iot, polandcentral
 ┌──────────────────────┐
 │ temp / hum / light   │  POST /telemetry + x-api-key
 │ кожен 20..100 мс     │ ─────────────────────────────►  [ingest]  HTTP trigger
 └──────────────────────┘ ◄──── 202 {id} або 400              │      (валідація, без обробки)
                                                             │ output binding (managed identity)
                                                             ▼
                                                  Service Bus Basic: черга "telemetry"
                                                  max_delivery_count = 3 → dead-letter
                                                             │
                                                             │ Service Bus trigger
                                                             ▼
                                                  [process_measurement]  диспетчер
                                                   ├─ temperature: F→C, C→F, діапазон, стрибок
                                                   ├─ humidity:    діапазон, стрибок
                                                   └─ light:       lx→fc, діапазон, стрибок
                                                             │ INSERT ... ON CONFLICT DO NOTHING
          ── VNet integration (snet-func) ───────────────────┼──────────────────────
                                                             ▼ TCP 5432, TLS, NSG лише з snet-func
                                                  PostgreSQL Flexible B1ms (snet-postgres,
                                                  без публічного доступу), БД iot,
                                                  таблиця measurements
                                                             ▲
 curl / браузер                                              │ SELECT ... ORDER BY measured_at DESC
 GET /sensors/{id}/history?from&to&limit ────────►  [sensor_history], [stats]  HTTP trigger
                                     ◄──── JSON

 Усі функції: один Function App func-iot-* (Flex Consumption, Python 3.13).
 Журнали і Live Metrics: Application Insights + Log Analytics.
```

## Компоненти і їхнє призначення

| Компонент | Ресурс Azure (Terraform) | Призначення |
|---|---|---|
| Емулятор | [`emulator/`](../emulator) (звичайний процес або Docker) | 3 датчики: температура, вологість, освітленість. Кожен надсилає вимірювання окремим POST зі своїм інтервалом 20..100 мс. Єдиний компонент поза serverless |
| Приймач | функція `ingest` (HTTP trigger), `azurerm_function_app_flex_consumption` | перевіряє `x-api-key`, валідує схему, кладе повідомлення в чергу через output binding, відповідає 202 з id або 400 з описом помилок. Даних не обробляє |
| Черга | `azurerm_servicebus_namespace` (Basic) + `azurerm_servicebus_queue` `telemetry` | буфер між прийманням і обробкою: згладжує піки, переживає збої обробника, дає повторну доставку (at-least-once) і dead-letter після 3 невдалих спроб |
| Обробник | функція `process_measurement` (Service Bus trigger) | одна функція-диспетчер: розгалуження за `sensor_type`, перевірка діапазону, перерахунок одиниць, відхилення від попереднього вимірювання, позначка аномалії, ідемпотентний запис у базу |
| База | `azurerm_postgresql_flexible_server` B1ms + БД `iot` | таблиця `measurements` з унікальним індексом `(sensor_id, measured_at)`: зберігання і запити історії |
| Історія | функція `sensor_history` (HTTP) | `GET /sensors/{sensor_id}/history?from&to&limit`, вимірювання у зворотному хронологічному порядку |
| Статистика | функція `stats` (HTTP) | лічильники для демонстрації: рядки, дублі, аномалії, затримка, кількість з'єднань з базою. Потрібна, бо база не має публічного доступу |
| Мережа | `azurerm_virtual_network`, 2 підмережі, NSG | функції виходять у VNet через VNet integration (snet-func), база живе в окремій делегованій підмережі. NSG пропускає 5432 лише з snet-func |
| Сховище функцій | `azurerm_storage_account` Standard LRS | стан хоста функцій і контейнер `app-package` з кодом |
| Моніторинг | `azurerm_application_insights` + `azurerm_log_analytics_workspace` | журнали, метрики, Live Metrics. Sampling у `host.json` і денний ліміт 0.15 ГБ |
| Деплой | `.github/workflows/lab3-functions.yml` | GitHub Actions через OIDC (identity `id-blog-github` з Lab 2), роль Website Contributor лише на цей function app |

## Чому так

- **Усе serverless, крім емулятора.** Функції Flex Consumption масштабуються від нуля і оплачуються за виконання. У простої немає жодного запущеного контейнера (на відміну від Lab 2).
- **HTTP trigger замість API Management.** Для одного маршруту з перевіркою ключа APIM зайвий: він коштує грошей і додає ще одну ланку. HTTP-тригер функції і є шлюзом, з його адреси приходять запити.
- **Service Bus Basic, а не Event Hubs.** Потрібна саме черга з підтвердженням кожного повідомлення, повторною доставкою і dead-letter. Event Hubs це журнал подій з оплатою за throughput unit. Basic коштує $0.05 за мільйон операцій без щомісячної плати.
- **Повторне використання.** Remote state у тому самому storage, що й Lab 1-2 (окремий ключ `lab3.tfstate`), та сама OIDC identity для GitHub Actions. Інфраструктура Lab 1-2 на момент роботи вже видалена, тому VNet і PostgreSQL для Lab 3 свої, у тій самій free-tier конфігурації, що в Lab 1.

Деталі: [INGEST.md](INGEST.md), [PROCESSING.md](PROCESSING.md), [DATA.md](DATA.md).
