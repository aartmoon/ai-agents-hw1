# Материалы для проверки

## Filesystem MCP

Итоговые серии используют текущие скиллы, официальный `@modelcontextprotocol/server-filesystem` 2.4.0 и `qwen/qwen3.5-9b` через локальный HTTP API LM Studio. Температура 0, режим `auto`, план выключен в обеих группах. Каждая серия состоит из 30 независимых запусков. Запросы, лимиты, снимки скиллов и policy приложены к отчётам. Данные трекера поставляются в репозитории, а usage получен от API.

Конфигурация замеров — Qwen3.5 9B safetensors 4-bit, окно 8192, `reasoning_effort=none`, максимум 4096 выходных токенов на запрос. Среда — Python 3.14.7, Node.js 26.13.0, MCP SDK 1.30.0, PyYAML 6.0.4, jsonschema 4.26.0 и referencing 0.37.0.

- [A/B без скиллов и со скиллами](eval/filesystem/summary.md), [CSV попыток](eval/filesystem/trials.csv).
- [Проверка open-tasks 1.0.0 и 2.0.0](updates/filesystem-open-tasks/summary.md), [CSV попыток](updates/filesystem-open-tasks/trials.csv), [решение](updates/filesystem-open-tasks/decision.json) и [установка скилла](filesystem/market-install.jsonl) и [проверка обновления](filesystem/market-update.jsonl).
- Связанный маршрут в браузере. [Установка скилла](filesystem/market.png) · [Подключение MCP](filesystem/settings.png) · [Подтверждение](filesystem/approval.png) · [Задача и уточнение](filesystem/dialog.png) · [Отказ](filesystem/refusal.png) · [Доктор](filesystem/doctor.png) · [Журнал eval](filesystem/eval.png) · [Решение по кандидату](filesystem/market-decision.png).
- [Результат работы агента](filesystem/open.json), [сессия демонстрации](sessions/ed60ff1f780d4fbe8ceaf9c417260198.json) и [её разбор](filesystem/doctor.json). Повторная ошибка MCP зафиксирована в [отдельной сессии](sessions/75d9a44ad659489c88fff545361ef572.json) и [отчёте доктора](filesystem/doctor-repeat.json).

У каждой строки в `trials.csv` и `trials.json` есть ID запуска и относительный путь к его JSONL в поле `journal`. Выходные файлы сохранены в `outputs/<case>-<variant><trial>/`. Каталоги `eval/filesystem` и `updates/filesystem-open-tasks` можно просматривать через UI по инструкции ниже.

В A/B версия без скиллов получила **12/15**, со скиллами — **15/15**. В сценарии отчёта результат вырос с **0/3** до **3/3**, а в выгрузке и остальных сценариях обе версии получили **3/3**. B выбрала скиллы по критериям во всех попытках. При сбое MCP B трижды дополнительно проверила рабочую папку через `list_files`, поэтому проверка вызовов пометила эти попытки отдельно от успешного результата. Средний суммарный расход вырос с 2 992,6 до 5 212,53 токена, примерно на 74%. Usage полный. Гипотеза подтвердилась для сортировки отчёта и роста расхода. Для выгрузки на этом наборе обе версии одинаково успешны. [Сводка A/B](eval/filesystem/summary.md).

В первой паре `deadlines` обе версии прочитали исходные данные, записали отчёт и перечитали его. A поставила дедлайн 27 ноября перед 25 ноября. B загрузила `deadline-report` перед чтением источника и записала строки в порядке возрастания дат. Программная проверка отклонила файл A и приняла B. [Журнал A1](eval/filesystem/agent/runs/2abf125d78a54612b7c9c50215c459ff.jsonl) · [Журнал B1](eval/filesystem/agent/runs/7a84ecbbf22844cc85d5d7f0eeea3c76.jsonl).

В сравнении версий обе получили **12/15**. Все попытки выгрузки в этой серии исчерпали лимит запросов после записи файла. В двух попытках 1.0.0 и одной 2.0.0 policy отклонила `list_files` с недопустимым путём. По правилу проверки этого достаточно для отклонения кандидата. Установленной осталась 1.0.0. Повторная проверка каталога сохранила одно сравнение кандидата. [Решение](updates/filesystem-open-tasks/decision.json) · [События маркета](filesystem/market-update.jsonl) · [Тесты применения, отклонения и отката](../../tests/studio/test_market.py).

## Просмотр в интерфейсе

После установки зависимостей по [основному README](../../README.md) запустите интерфейс с копией данных. Для просмотра сохранённых отчётов, журналов и диалогов LM Studio не требуется.

```bash
evidence_view=$(mktemp -d)
cp -R tracker/evidence/sessions tracker/evidence/runs "$evidence_view/"
mkdir -p "$evidence_view/eval" "$evidence_view/updates"
cp -R tracker/evidence/eval/filesystem "$evidence_view/eval/"
cp -R tracker/evidence/updates/filesystem-open-tasks "$evidence_view/updates/"
python3 -m console_agent ui --data "$evidence_view"
```

Откройте интерфейс на `http://127.0.0.1:8765`. В «Eval» доступны обе серии и журналы отдельных попыток. В списке сессий доступны сохранённые диалоги, их события, расходы и разбор доктора.
