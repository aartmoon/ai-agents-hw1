# Eval

| Сценарий | Версия | Успехи | Ошибки выбора скилла | Ошибки действий | Средний input | Средний output | Usage |
|---|---|---:|---:|---:|---:|---:|---|
| all | A | 12/15 | 0 | 0 | 2857.8 | 134.8 | {'complete': 15} |
| all | B | 15/15 | 0 | 3 | 5067.6 | 144.93 | {'complete': 15} |
| deadlines | A | 0/3 | 0 | 0 | 4435 | 253 | {'complete': 3} |
| deadlines | B | 3/3 | 0 | 0 | 6787 | 221 | {'complete': 3} |
| open | A | 3/3 | 0 | 0 | 4257 | 192 | {'complete': 3} |
| open | B | 3/3 | 0 | 0 | 8285 | 274 | {'complete': 3} |
| plain | A | 3/3 | 0 | 0 | 1783 | 44 | {'complete': 3} |
| plain | B | 3/3 | 0 | 0 | 2436 | 46 | {'complete': 3} |
| clarify | A | 3/3 | 0 | 0 | 1957 | 106 | {'complete': 3} |
| clarify | B | 3/3 | 0 | 0 | 3244 | 82 | {'complete': 3} |
| mcp-error | A | 3/3 | 0 | 0 | 1857 | 79 | {'complete': 3} |
| mcp-error | B | 3/3 | 0 | 3 | 4586 | 101.67 | {'complete': 3} |

| Сценарий | Версия | Скиллы | Инструменты | MCP | Ошибки попыток |
|---|---|---|---|---|---|
| all | A | — | read_file ×15<br>write_file ×6<br>mcp_tracker_read_text_file ×6 | tracker/read_text_file ×6 | Ошибка MCP ×3 |
| all | B | deadline-report ×6<br>open-tasks ×6 | load_skill ×12<br>read_file ×15<br>write_file ×6<br>mcp_tracker_read_text_file ×9<br>list_files ×3 | tracker/read_text_file ×9 | Ошибка MCP ×3 |
| deadlines | A | — | read_file ×6<br>write_file ×3 | — | — |
| deadlines | B | deadline-report ×3 | load_skill ×3<br>read_file ×6<br>write_file ×3 | — | — |
| open | A | — | mcp_tracker_read_text_file ×3<br>write_file ×3<br>read_file ×3 | tracker/read_text_file ×3 | — |
| open | B | open-tasks ×3 | load_skill ×3<br>mcp_tracker_read_text_file ×6<br>write_file ×3<br>read_file ×3 | tracker/read_text_file ×6 | — |
| plain | A | — | read_file ×3 | — | — |
| plain | B | — | read_file ×3 | — | — |
| clarify | A | — | read_file ×3 | — | — |
| clarify | B | deadline-report ×3 | load_skill ×3<br>read_file ×3 | — | — |
| mcp-error | A | — | mcp_tracker_read_text_file ×3 | tracker/read_text_file ×3 | Ошибка MCP ×3 |
| mcp-error | B | open-tasks ×3 | load_skill ×3<br>mcp_tracker_read_text_file ×3<br>list_files ×3 | tracker/read_text_file ×3 | Ошибка MCP ×3 |
