# Reliability: never miss a scheduled post
Session reminders (CronCreate) disappear on every nap, restart or crash. Three layers cover this:

1. **Written reminders.** Every reminder, recurring or one-shot, is listed in `brain/reminders.md` with its
   full prompt (file paths, approval already given, limits). `bin/cron-guard` shows the list until recreated.
2. **Resume after nap.** A restarted session does nothing until it receives a message, so `jarvis nap`
   types a resume request into the new session.
3. **Alert outside the session.** Posts with a fixed time go in `brain/publishing-schedule.md`. A systemd
   timer runs `tools/publish_alert.py` and warns on Telegram if a post is not ticked 20 minutes later.

Habits: set a pre-check before the posting time (files present, phone reachable), a safety-net check after it
(look at the profile first: never post twice), and tick a post only after seeing it online.
