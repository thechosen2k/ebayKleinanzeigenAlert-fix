import json
import os
import time
from typing import Optional, Tuple

from ebAlert import create_logger
from ebAlert.core.config import settings

log = create_logger(__name__)

# One bad run can be a network blip or a single 403, so require this many in a row.
CONSECUTIVE_RUNS = 2


def _load() -> dict:
    if os.path.exists(settings.HEALTH_FILE_LOCATION):
        try:
            with open(settings.HEALTH_FILE_LOCATION, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            log.error(exc)
            return {}
    return {}


def _save(data: dict) -> None:
    with open(settings.HEALTH_FILE_LOCATION, "w") as f:
        json.dump(data, f)


def _fmt(ts: float) -> str:
    return time.strftime("%d.%m. %H:%M", time.localtime(ts))


def _duration(seconds: float) -> str:
    hours = int(seconds // 3600)
    return f"{hours // 24} T {hours % 24} Std" if hours >= 24 else f"{hours} Std {int(seconds % 3600 // 60)} Min"


def alert_text(event: str, source: str, failed: int, total: int, empty: int, since: float) -> str:
    """Telegram text (HTML) for an event returned by record_run."""
    name = source.upper()
    if event == "recovered":
        return f"\u2705 <b>{name} läuft wieder</b>\n\nAusfall seit {_fmt(since)} ({_duration(time.time() - since)})."
    again = "\n(Erinnerung - die Störung besteht weiterhin)" if event == "reminder" else ""
    return (
        f"\U0001F6A8\U0001F6A8\U0001F6A8 <b>STÖRUNG: {name}</b> \U0001F6A8\U0001F6A8\U0001F6A8\n\n"
        f"<b>Es werden KEINE {name}-Treffer mehr gemeldet!</b>\n"
        f"{failed} von {total} Abrufen fehlgeschlagen, {empty} lieferten 0 Treffer.\n"
        f"Seit {_fmt(since)} ({_duration(time.time() - since)}). "
        f"Vermutlich Seitenänderung oder IP-Sperre (Cloudflare/Akamai).{again}"
    )


def record_run(source: str, total: int, failed: int, empty: int) -> Optional[Tuple[str, float]]:
    """
    Call once per run and source with the aggregate results over all of that source's links.

    A single niche search can legitimately return zero items for days, so that is not a useful
    per-link signal. A site change or an IP block hits every link of a source at once, so the
    signal is: every fetch failed, or (with enough links to judge) most fetches failed or came
    back empty.

    Returns None, or (event, since) where event is "down" (after CONSECUTIVE_RUNS bad runs in a
    row), "reminder" (every HEALTH_REMINDER_HOURS while it stays down) or "recovered" (first good
    run after an alert). since is when the first bad run happened.
    """
    if total == 0:
        return None

    all_failed = failed == total
    mostly_bad = (
        total >= settings.HEALTH_MIN_LINKS
        and (failed + empty) / total >= settings.HEALTH_EMPTY_RATIO_THRESHOLD
    )

    data = _load()
    state = data.get(source) or {}
    now = time.time()
    event = None
    if all_failed or mostly_bad:
        state["streak"] = state.get("streak", 0) + 1
        state.setdefault("since", now)
        if state["streak"] >= CONSECUTIVE_RUNS and not state.get("alerted"):
            state["alerted"], state["last_alert"], event = True, now, "down"
        elif state.get("alerted") and now - state.get("last_alert", 0) >= settings.HEALTH_REMINDER_HOURS * 3600:
            state["last_alert"], event = now, "reminder"
        result = (event, state["since"]) if event else None
    else:
        result = ("recovered", state["since"]) if state.get("alerted") and "since" in state else None
        state = {"streak": 0, "alerted": False}
    data[source] = state
    _save(data)
    return result
