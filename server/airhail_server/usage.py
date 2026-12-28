"""Email the owner when their app nears, and reaches, its monthly command limit."""

from __future__ import annotations

import time

LEVELS = (100, 80)          # percent of the limit, the higher first


def warn(settings, stats, store, mail, key: str) -> None:
    """Send the warning that is due, if any. Never fails a command."""
    try:
        cap = settings.monthly_limits.get(key)
        if not (cap and mail.on and store):
            return
        used = stats.month_count(key)
        level = next((x for x in LEVELS if used * 100 >= cap * x), None)
        if level is None:
            return
        email = store.claim_warning(key, f"{time.strftime('%Y-%m', time.gmtime(stats.clock()))}:{level:03}")
        if not email:
            return
        reached = level == 100
        mail.send(email, "AirHail: your monthly commands are used up" if reached
                  else "AirHail: most of your monthly commands are used",
                  (f"All {cap:,} voice commands for this month are used, so voice has stopped until the "
                   "month ends.\n" if reached else
                   f"{used:,} of your {cap:,} voice commands for this month are used. Voice stops when "
                   "they run out.\n") + "\nAsk your AirHail contact if you need more.\n")
    except Exception as e:
        stats.log(f"A limit warning couldn't be sent ({type(e).__name__}).")
