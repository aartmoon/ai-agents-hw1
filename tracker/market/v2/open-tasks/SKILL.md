---
name: open-tasks
description: Use for exporting open assignment IDs as a JSON array, including conditional exports from a tracker or archive that may be unavailable. Markdown deadline reports or date filtering use a different skill.
---
1. Use the user's requested task source. For tracker data, call the available tracker read tool.
2. If the source fails, report the error and leave the output untouched.
3. Write a JSON array of unique string IDs with status exactly open. Verify the local output with read_file and check its IDs against the tracker data. Use MCP only for the source.
4. A closed or completed assignment must never be included. Preserve the requested output filename.
