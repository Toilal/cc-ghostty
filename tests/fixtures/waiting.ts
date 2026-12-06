// The watcher's files the mod reads, as the Python writers produce them, and how
// long a walk by hand holds the switches. What follows `export default` is JSON:
// tests/test_contract.py reads it too.
export default {
  "by_hand_seconds": 600,
  "sessions.json": [
    { "session": "api-id", "name": "api", "state": "working", "since": 900.5, "queued": false },
    { "session": "web-id", "name": "web", "state": "done", "since": 950.5, "queued": false },
    { "session": "docs-id", "name": "docs", "state": "waiting", "since": 980.5, "queued": true }
  ],
  "pending.json": {
    "from_session": "web-id",
    "to_session": "docs-id",
    "to_name": "docs",
    "kind": "waiting",
    "announced_at": 999.5,
    "deadline": 1004.5
  },
  "trail.json": {
    "sessions": ["api-id", "web-id"],
    "names": ["api", "web"],
    "index": 1,
    "moved_at": 990.5,
    "auto": true
  }
}
