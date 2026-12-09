"""Adding reminders and calendar events to the Mac's own Reminders and Calendar apps (they then sync to the
user's iPhone through iCloud), and reading what's coming up. Uses AppleScript; the first time, macOS asks
the user to allow Local AI to control Reminders / Calendar."""
import datetime
import subprocess
import sys


class MacAppError(Exception):
    pass


DATE_FN = '''
on mkdate(y, m, d, secs)
  set t to current date
  set day of t to 1
  set year of t to y
  set month of t to m
  set day of t to d
  set time of t to secs
  return t
end mkdate

on iso(d)
  set mm to (month of d) as integer
  return ((year of d) as text) & "-" & text -2 thru -1 of ("0" & mm) & "-" & text -2 thru -1 of ("0" & (day of d)) & "T" & text -2 thru -1 of ("0" & (hours of d)) & ":" & text -2 thru -1 of ("0" & (minutes of d))
end iso
'''


def _parse(when):
    """'2026-12-12T10:00', '2026-12-12 10:00' or '2026-12-12' -> (datetime, has_time)."""
    when = str(when or "").strip().replace(" ", "T")
    if not when:
        return None, False
    try:
        if "T" in when:
            return datetime.datetime.fromisoformat(when[:16]), True
        return datetime.datetime.fromisoformat(when[:10]), False
    except ValueError:
        raise MacAppError(f"I couldn't understand the date '{when}'.")


def _osa(script, *args):
    if sys.platform != "darwin":
        raise MacAppError("Reminders and Calendar only work on a Mac.")
    r = subprocess.run(["osascript", "-", *[str(a) for a in args]], input=script, capture_output=True, text=True,
                       timeout=60)
    if r.returncode != 0:
        err = r.stderr.strip()
        if "-1743" in err or "not allowed" in err.lower() or "not authori" in err.lower():
            raise MacAppError("Local AI isn't allowed to use that app yet. Open System Settings > Privacy & Security > "
                              "Automation, and turn on Reminders and Calendar under Local AI. (If Local AI isn't "
                              "listed, download the latest app once from the README.)")
        raise MacAppError(err.splitlines()[-1] if err else "AppleScript failed")
    return r.stdout.strip()


def _date_args(dt):
    return [dt.year, dt.month, dt.day, dt.hour * 3600 + dt.minute * 60]


def add_reminder(title, due=None, notes="", list_name=""):
    dt, has_time = _parse(due)
    script = DATE_FN + '''
on run argv
  set {t, n, ln, hasDue} to items 1 thru 4 of argv
  tell application "Reminders"
    set theList to default list
    if ln is not "" then
      if exists list ln then set theList to list ln
    end if
    set r to make new reminder at end of reminders of theList with properties {name:t}
    if n is not "" then set body of r to n
    if hasDue is "1" then
      set d to my mkdate((item 5 of argv) as integer, (item 6 of argv) as integer, (item 7 of argv) as integer, (item 8 of argv) as integer)
      if (item 9 of argv) is "1" then
        set due date of r to d
        set remind me date of r to d
      else
        set allday due date of r to d
      end if
    end if
    return name of theList
  end tell
end run'''
    args = [title, notes or "", list_name or "", "1" if dt else "0"]
    if dt:
        args += _date_args(dt) + ["1" if has_time else "0"]
    list_used = _osa(script, *args)
    return {"kind": "reminder", "title": title, "when": _nice(dt, has_time), "where": list_used}


def add_event(title, start, end=None, location="", notes="", calendar=""):
    s, has_time = _parse(start)
    if not s:
        raise MacAppError("An event needs a start date.")
    e, _ = _parse(end) if end else (None, False)
    if not e or e <= s:
        e = s + (datetime.timedelta(hours=1) if has_time else datetime.timedelta(days=1))
    script = DATE_FN + '''
on run argv
  set {t, loc, n, cn, allDay} to items 1 thru 5 of argv
  set s to my mkdate((item 6 of argv) as integer, (item 7 of argv) as integer, (item 8 of argv) as integer, (item 9 of argv) as integer)
  set e to my mkdate((item 10 of argv) as integer, (item 11 of argv) as integer, (item 12 of argv) as integer, (item 13 of argv) as integer)
  tell application "Calendar"
    set cal to missing value
    if cn is not "" then
      if exists calendar cn then set cal to calendar cn
    end if
    if cal is missing value then
      repeat with c in calendars
        if writable of c and name of c is not "Birthdays" then
          set cal to c
          exit repeat
        end if
      end repeat
    end if
    set ev to make new event at end of events of cal with properties {summary:t, start date:s, end date:e, allday event:(allDay is "1")}
    if loc is not "" then set location of ev to loc
    if n is not "" then set description of ev to n
    return name of cal
  end tell
end run'''
    cal = _osa(script, title, location or "", notes or "", calendar or "", "0" if has_time else "1",
               *_date_args(s), *_date_args(e))
    return {"kind": "event", "title": title, "when": _nice(s, has_time) + (f" – {e:%H:%M}" if has_time else ""),
            "where": cal}


def agenda(days=1):
    """Calendar events and due reminders from now until the end of `days` days, as text."""
    days = max(1, min(int(days or 1), 31))
    script = DATE_FN + '''
on run argv
  set s to current date
  set time of s to 0
  set e to s + ((item 1 of argv) as integer) * days
  set out to ""
  tell application "Calendar"
    repeat with c in calendars
      try
        repeat with ev in (every event of c whose start date is greater than or equal to s and start date is less than e)
          set out to out & "EVENT|" & my iso(start date of ev) & "|" & (summary of ev) & "|" & (name of c) & linefeed
        end repeat
      end try
    end repeat
  end tell
  tell application "Reminders"
    repeat with r in (every reminder whose completed is false and due date is greater than or equal to s and due date is less than e)
      set out to out & "REMINDER|" & my iso(due date of r) & "|" & (name of r) & "|" & linefeed
    end repeat
  end tell
  return out
end run'''
    rows = []
    for line in _osa(script, days).splitlines():
        kind, when, title, cal = (line.split("|") + ["", "", "", ""])[:4]
        rows.append((when, f"{when[:16].replace('T', ' ')}  {'📅' if kind == 'EVENT' else '☑️'} {title}"
                           + (f" ({cal})" if cal else "")))
    rows.sort()
    return "\n".join(r for _, r in rows) or "Nothing on the calendar or due in Reminders."


def _nice(dt, has_time):
    if not dt:
        return ""
    fmt = "%a %-d %b %Y" + (" at %H:%M" if has_time else "")
    return dt.strftime(fmt)
