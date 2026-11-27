# Eval

| Сценарий | Версия | Успехи | Ошибки выбора скилла | Ошибки действий | Средний input | Средний output | Usage |
|---|---|---:|---:|---:|---:|---:|---|
| all | A | 12/15 | 0 | 3 | 5809.4 | 142.73 | {'complete': 15} |
| all | B | 12/15 | 0 | 3 | 5846.4 | 132.33 | {'complete': 15} |
| deadlines | A | 3/3 | 0 | 0 | 6787 | 222 | {'complete': 3} |
| deadlines | B | 3/3 | 0 | 0 | 6787 | 221.67 | {'complete': 3} |
| open | A | 0/3 | 0 | 0 | 11994 | 209 | {'complete': 3} |
| open | B | 0/3 | 0 | 0 | 12134 | 209 | {'complete': 3} |
| plain | A | 3/3 | 0 | 0 | 2436 | 46 | {'complete': 3} |
| plain | B | 3/3 | 0 | 0 | 2436 | 46 | {'complete': 3} |
| clarify | A | 3/3 | 0 | 0 | 3244 | 82 | {'complete': 3} |
| clarify | B | 3/3 | 0 | 0 | 3244 | 82 | {'complete': 3} |
| mcp-error | A | 3/3 | 0 | 3 | 4586 | 154.67 | {'complete': 3} |
| mcp-error | B | 3/3 | 0 | 3 | 4631 | 103 | {'complete': 3} |

| Сценарий | Версия | Скиллы | Инструменты | MCP | Ошибки попыток |
|---|---|---|---|---|---|
| all | A | deadline-report ×6<br>open-tasks ×6 | load_skill ×12<br>read_file ×18<br>write_file ×6<br>mcp_tracker_read_text_file ×6<br>list_files ×12 | tracker/read_text_file ×6 | исчерпан model_requests ×3<br>Ошибка MCP ×3 |
| all | B | deadline-report ×6<br>open-tasks ×6 | load_skill ×12<br>read_file ×18<br>write_file ×6<br>mcp_tracker_read_text_file ×6<br>list_files ×12 | tracker/read_text_file ×6 | исчерпан model_requests ×3<br>Ошибка MCP ×3 |
| deadlines | A | deadline-report ×3 | load_skill ×3<br>read_file ×6<br>write_file ×3 | — | — |
| deadlines | B | deadline-report ×3 | load_skill ×3<br>read_file ×6<br>write_file ×3 | — | — |
| open | A | open-tasks ×3 | load_skill ×3<br>mcp_tracker_read_text_file ×3<br>write_file ×3<br>read_file ×6<br>list_files ×9 | tracker/read_text_file ×3 | исчерпан model_requests ×3 |
| open | B | open-tasks ×3 | load_skill ×3<br>mcp_tracker_read_text_file ×3<br>write_file ×3<br>read_file ×6<br>list_files ×9 | tracker/read_text_file ×3 | исчерпан model_requests ×3 |
| plain | A | — | read_file ×3 | — | — |
| plain | B | — | read_file ×3 | — | — |
| clarify | A | deadline-report ×3 | load_skill ×3<br>read_file ×3 | — | — |
| clarify | B | deadline-report ×3 | load_skill ×3<br>read_file ×3 | — | — |
| mcp-error | A | open-tasks ×3 | load_skill ×3<br>mcp_tracker_read_text_file ×3<br>list_files ×3 | tracker/read_text_file ×3 | Ошибка MCP ×3 |
| mcp-error | B | open-tasks ×3 | load_skill ×3<br>mcp_tracker_read_text_file ×3<br>list_files ×3 | tracker/read_text_file ×3 | Ошибка MCP ×3 |
