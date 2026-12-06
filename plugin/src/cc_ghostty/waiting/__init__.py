"""The sessions waiting for the user: the queue and round the band shows, and the
automatic switches to them once the user is idle (`auto_switch`).

One watcher per machine (`cc-ghostty watch`), started by the sessions in Ghostty and
gone once none runs there. Every second it reads how long the user has been idle and
which terminal has the keyboard (the focused Ghostty window's title, matched to a
session's name), lists every session in Ghostty for the bands (`sessions.json`, see
`roster`) and marks the sessions the user reaches as visited. When the user, in a
Claude session that does not wait for them itself and whose `auto_switch` is on, has
touched nothing for that session's delay, it announces a switch to the next session
of the queue that `auto_switch` lets it take the user to: `pending.json`, which the
mod of the session being left shows as a countdown by its band's button. Input
cancels it; else the watcher focuses that session. One switch per idle period: the
next waits for the user to act and go idle again. A key pressed always ends an idle
spell (the session's mod notes it in `keyboard`), mouse input only when seen again
within a second: a mouse nudged does not; during a countdown any input calls the
switch off.

Each switch extends the round's trail (`trail.json`), which the band of the session
reached lets the user walk back and forth; walking it from a band shown all the
time pauses the switches until the user resumes them (`by-hand`). A switch the user
does nothing after for RETURN_SECONDS is undone: back to the session it left, which
rings again. Once the queue is empty, the watcher brings the user back to where the
round started; once nothing waits and no switch is under way, the trail is cleared.
"""
