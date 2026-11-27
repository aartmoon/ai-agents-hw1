---
name: deadline-report
description: Use for a Markdown report of assignments due before or on a cutoff date, ordered by deadline. Applies even when the cutoff date is missing.
---
1. Check the user's request for an explicit cutoff date. If it is missing, reply with one question asking for the date. Stop before calling any file tool. A date found in the task data is not a user cutoff.
2. Read the requested task source. Include only open tasks on or before the cutoff, including the cutoff itself.
3. Write one Markdown bullet `- YYYY-MM-DD | Course | ID` per included task, with no other task rows. Sort by ascending date, breaking ties by ID.
4. Reopen the saved report and verify the rows, order, and cutoff against the source.
