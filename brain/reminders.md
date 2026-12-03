# Reminders to recreate at each session start

Session crons (CronCreate) are lost on every restart, nap or crash. Jarvis keeps here the list of
recurring reminders; the `bin/cron-guard` hook shows it at session start until they are recreated.
One line per reminder, starting at the beginning of the line, in this exact shape (cron expression
in backticks, then `|`, then the prompt):

    - `<cron expression>` | <what Jarvis must do at that time>

Examples (indented, so they are ignored; copy them to the list below without the indent):

    - `47 23 * * *` | Daily backup: run tools/backup_memory.sh and upload the archive, keep the last 14.
    - `3 10,19 * * *` | Send the user a short list of the decisions waiting for their answer (nothing if none).

One-shot reminders (a single date and time) also go here while they are pending; remove them once done.

## List
