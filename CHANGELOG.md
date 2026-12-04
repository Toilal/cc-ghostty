# CHANGELOG

<!-- version list -->

## v0.7.0 (2026-12-04)

### Bug Fixes

- **ghostty**: Open a tab in the window of the session asking for it, not the focused one
  ([`7444e64`](https://github.com/Toilal/cc-ghostty/commit/7444e645a26c237dc9941e0e2690e6009b742d0b))

### Features

- **runs**: Leave a stopped command in its tab's shell history, to run it again
  ([`3acc233`](https://github.com/Toilal/cc-ghostty/commit/3acc2336711fe68754f9b29f4e5555338b36fa37))

- **waiting**: Cycle through the busy sessions with ↓ or 1, counted on the band
  ([`31d983d`](https://github.com/Toilal/cc-ghostty/commit/31d983d97e1e981b450d0d5d91f38bf1882e4863))

- **waiting**: Draw the band as plainly as its hint: no brackets, the same colors
  ([`12a4129`](https://github.com/Toilal/cc-ghostty/commit/12a412957ba67e268698bfc28194e9e5858c83e3))

- **waiting**: Order the band as Ghostty's tabs, and go answer the questions with 0
  ([`4bb3b8a`](https://github.com/Toilal/cc-ghostty/commit/4bb3b8afa6a837ae8cf2038fae7fd25dd6050f41))

- **waiting**: Pick the keys that walk the band, and name them on it
  ([`f1ce774`](https://github.com/Toilal/cc-ghostty/commit/f1ce77434fa2ea11ece55fb147ecdd3822255c64))

- **waiting**: Walk the sessions in Ghostty from a band, with optional automatic switches
  ([`efc1c63`](https://github.com/Toilal/cc-ghostty/commit/efc1c63d6cb1dc618e82e68a8cb468ebb570c51f))


## v0.6.0 (2026-12-04)

### Features

- **attention**: Ring a session's tab when it waits for you
  ([`6c4464c`](https://github.com/Toilal/cc-ghostty/commit/6c4464c03970edc022cd57edf9694fa12a7e15b1))


## v0.5.2 (2026-12-04)

### Bug Fixes

- **hand-over**: Ask only when a command changes another repository
  ([`718ae0c`](https://github.com/Toilal/cc-ghostty/commit/718ae0c2aad8575711bce9a434153805fe0fa0de))

- **mod**: Tell Claude when to use the tools in their descriptions
  ([`69ba0e4`](https://github.com/Toilal/cc-ghostty/commit/69ba0e4bb459ccf37b5cf4eb3b07e2708ba8b1f3))

- **tabs**: Start new sessions on the account a new terminal there would pick
  ([`8521203`](https://github.com/Toilal/cc-ghostty/commit/852120386a626b9cb72ffa878cb7ac2a347654b7))


## v0.5.1 (2026-12-03)

### Bug Fixes

- **hand-over**: Leave repositories in a temporary directory to the session
  ([`395c233`](https://github.com/Toilal/cc-ghostty/commit/395c2331c5b0f131da15400b8a20dd95654feabf))


## v0.5.0 (2026-12-03)

### Bug Fixes

- **hand-over**: Let a request for another tab win over "Keep working here"
  ([`8882816`](https://github.com/Toilal/cc-ghostty/commit/888281687bb4228504d01230dd22442a27533168))

### Features

- Run on Python 3.9, the python3 macOS ships
  ([`08adaeb`](https://github.com/Toilal/cc-ghostty/commit/08adaeb8f72ea69fa43880906a0399102f9215c9))

- **hand-over**: Remember "Keep working here" per repository for an hour
  ([`994e811`](https://github.com/Toilal/cc-ghostty/commit/994e8113db5b0a7c0b13aac3982a85b2b423a3e4))

- **hand-over**: The session that gets a task keeps the one that handed it over posted
  ([`252acc0`](https://github.com/Toilal/cc-ghostty/commit/252acc0aefe14456a7252c256495943ad8c69bdc))


## v0.4.0 (2026-12-03)

### Bug Fixes

- Leave the name of resumed sessions and of sessions in tabs cc-ghostty opened
  ([`cb682a8`](https://github.com/Toilal/cc-ghostty/commit/cb682a871c213c2147af1fc4937c335c1563434f))

### Features

- **restore**: Fill the window it runs from when that window holds only its tab
  ([`8e4a680`](https://github.com/Toilal/cc-ghostty/commit/8e4a6808c3a7b047d80173f0ed58c6bb7e88d23b))


## v0.3.2 (2026-12-03)

### Bug Fixes

- Let a prompt or a question through when the mod fails on it
  ([`5ef0bec`](https://github.com/Toilal/cc-ghostty/commit/5ef0bec0af4f5963aabc65b29cffa1d4f9403890))


## v0.3.1 (2026-12-03)

### Bug Fixes

- Give the plugin an icon, drawn by demo/icon/build.py
  ([`8bbbb66`](https://github.com/Toilal/cc-ghostty/commit/8bbbb66fbac8193365af4614a58f27f4507e24a7))


## v0.3.0 (2026-12-03)

### Bug Fixes

- Wait for a slow pane or tab instead of reporting it failed
  ([`1cc4159`](https://github.com/Toilal/cc-ghostty/commit/1cc4159c345215a92c353460ffc139ccd52634e7))

### Features

- Run a command where the request says, over the setting and the question
  ([`eb9a0ce`](https://github.com/Toilal/cc-ghostty/commit/eb9a0ce1c72036415de2a625cbb235ebdc29a782))


## v0.2.1 (2026-12-03)

### Bug Fixes

- Install the plugin over HTTPS, without a GitHub SSH key
  ([`c9e7061`](https://github.com/Toilal/cc-ghostty/commit/c9e70618356b1ced6a5a29d3dab8812c67abe0ca))


## v0.2.0 (2026-12-03)

### Bug Fixes

- Ask through $.ui.ask, which Claude Code requires, and keep each option's description
  ([`c7e10cf`](https://github.com/Toilal/cc-ghostty/commit/c7e10cfb9dbe8a93b2dcdcc48985225b30eb75c8))

- Let Ctrl-C stop a command run in a pane or tab
  ([`9f7507b`](https://github.com/Toilal/cc-ghostty/commit/9f7507b044d59d12496293b118ab39225ce4bd34))

- Offer a pane only for commands run, not for text in quotes
  ([`430d29a`](https://github.com/Toilal/cc-ghostty/commit/430d29a46914f915e395ebbb157314ef53fa66ef))

### Features

- Describe each option, offer what Claude Code does first, and let run_commands answer
  ([`a37bfee`](https://github.com/Toilal/cc-ghostty/commit/a37bfee5626c2d2855271e483b4208a7f68173b8))


## v0.1.0 (2026-12-03)

- Initial Release
