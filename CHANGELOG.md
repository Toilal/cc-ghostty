# CHANGELOG

<!-- version list -->

## v0.8.0 (2026-12-05)

### Bug Fixes

- **cli**: Open-tab, open-tabs and split fail when Ghostty cannot be driven
  ([`684dc67`](https://github.com/Toilal/cc-ghostty/commit/684dc67dc22b9e57bc5547e7682dcd4e2d62f95d))

- **cli**: Start claude with its prompt after --
  ([`59003f5`](https://github.com/Toilal/cc-ghostty/commit/59003f50566ff76ff69c5f2a51771b5136cf4995))

- **ghostty**: Bound every Ghostty call on Linux, and survive a killed split
  ([`eb72d1b`](https://github.com/Toilal/cc-ghostty/commit/eb72d1ba0f6b62196ed64340796f23204eabc4fc))

- **ghostty**: Leave a Ghostty that is not running closed on macOS
  ([`4fea6f6`](https://github.com/Toilal/cc-ghostty/commit/4fea6f60abb27875aca7b239b348628888cd9233))

- **ghostty**: Open a plan's tabs in order, bringing the caller back before the first only
  ([`c71e962`](https://github.com/Toilal/cc-ghostty/commit/c71e962a3cdb13fa63cab52b41bdf5e8f13d877a))

- **hand-over**: Report a task an open tab did not get, and ask again
  ([`b7c0c3e`](https://github.com/Toilal/cc-ghostty/commit/b7c0c3e2e9e1f0dcb31908b1a8e11a3bb002833a))

- **linux**: Every tab of a new window, asked of its tab bar
  ([`dee94b7`](https://github.com/Toilal/cc-ghostty/commit/dee94b7105949f7d8ecee3af7527e73fb4df4a24))

- **mod**: Ask about the places a Bash command writes, with their paths resolved
  ([`3c69ea5`](https://github.com/Toilal/cc-ghostty/commit/3c69ea5f411abfe70381ea64c480339f43a48d7b))

- **mod**: Bound the CLI calls by what they do, retry a failed root, route a directory once
  ([`8f415e1`](https://github.com/Toilal/cc-ghostty/commit/8f415e18079f20426a12ac80bae3c9001bab1daf))

- **mod**: Commands for a pane or a tab meet Claude Code's permissions
  ([`8d1fe34`](https://github.com/Toilal/cc-ghostty/commit/8d1fe34d8328d0c18cd576c3aa8306f24e005544))

- **mod**: Record a session's states one signal process at a time
  ([`f8dd6f0`](https://github.com/Toilal/cc-ghostty/commit/f8dd6f0b59d72838ff60d9d37c303c5ec819c856))

- **mod**: The Bash guard reads each command for those that keep running
  ([`2cea498`](https://github.com/Toilal/cc-ghostty/commit/2cea498b6db13db7d2079dbb3c6fbac4c2f78179))

- **procs**: Take an unreadable ps table for a failed one, not for every process dead
  ([`7f4a56e`](https://github.com/Toilal/cc-ghostty/commit/7f4a56e62df30bda221fa9151b7ca0267de455e0))

- **restore**: Reopen each tab once, on the conversation Claude moved to the background
  ([`3bae620`](https://github.com/Toilal/cc-ghostty/commit/3bae6203f4eb73b02c94678d913711ed378a0786))

- **skills**: Shorter descriptions, window folded into tab, current band text
  ([`00a7cb2`](https://github.com/Toilal/cc-ghostty/commit/00a7cb2da7904eaf9b36eb422bd6aecf8e762653))

- **watcher**: Mark visited only the state the watcher saw
  ([`14e5e99`](https://github.com/Toilal/cc-ghostty/commit/14e5e9962f04d763594db30d249f325542b69a58))

- **watcher**: Survive a failing tick, and stop asking for an idle time the desktop cannot tell
  ([`3672dc6`](https://github.com/Toilal/cc-ghostty/commit/3672dc6513a64f6ee01269eb2283405531f03edf))

### Features

- **band**: At the end of the prompt's footer by default, and only once another session is open
  ([`19fa752`](https://github.com/Toilal/cc-ghostty/commit/19fa7521aba81960aadc275f23cf32006ce4d5ba))

- **band**: Its keys with a modifier walk it even with a draft in the prompt box
  ([`0ad8fb9`](https://github.com/Toilal/cc-ghostty/commit/0ad8fb9e1594985b65628153f472a1cc78ba04b4))

- **band**: Offer the session at work even when it is the only one, from another session
  ([`54ed1b3`](https://github.com/Toilal/cc-ghostty/commit/54ed1b3854e1a64e527130856e875631841f63aa))

- **doctor**: Catch the failures users actually hit
  ([`3f999a6`](https://github.com/Toilal/cc-ghostty/commit/3f999a6d81ed2580124e669249a24ce7772a08a3))

- **doctor**: Mask home paths, emails and terminal titles by default
  ([`be6e34b`](https://github.com/Toilal/cc-ghostty/commit/be6e34b6ae41bbe8faabb668b960850d49610504))

- **hand-over**: Report_back delivers only to sessions that handed a task over
  ([`b675030`](https://github.com/Toilal/cc-ghostty/commit/b67503054f243835748296e63f660fd1a92737e3))

- **mod**: Options to turn off the cross-repository question and automatic naming
  ([`392a63f`](https://github.com/Toilal/cc-ghostty/commit/392a63f0b4dde451c009253969e16397deff6906))

- **restore**: Choose sessions by name or repository
  ([`ed05d39`](https://github.com/Toilal/cc-ghostty/commit/ed05d39faf8f4855f74fd8963f25d4ce753c2e22))

- **state**: One helper for the state files, atomic and locked
  ([`d402233`](https://github.com/Toilal/cc-ghostty/commit/d4022332fc55cc82aa319ba67348d4aeef0bf2d6))

### Performance Improvements

- A watcher and a mod that cost next to nothing while sessions run
  ([`a04052e`](https://github.com/Toilal/cc-ghostty/commit/a04052e86cb1f6f78b5c0bbcddbe91ac29edb1c9))

- **linux**: Read Ghostty's tabs over the accessibility bus, and let the watcher snapshot them
  ([`c9eef3e`](https://github.com/Toilal/cc-ghostty/commit/c9eef3e3afc4b00f135790d874497270a66af1b0))

- **procs**: One ps per process on macOS, one table per poll, stale entries told apart
  ([`6bedc2f`](https://github.com/Toilal/cc-ghostty/commit/6bedc2f7b966948cfe44e0a9553f7967216c7e39))

- **registry**: Index the config dirs of the records, read at each state change
  ([`e828de7`](https://github.com/Toilal/cc-ghostty/commit/e828de7bcfe52c65d54291d2ac37eb1636d45a43))

- **restore**: Read no transcript of a session older than --since
  ([`9944da2`](https://github.com/Toilal/cc-ghostty/commit/9944da2cb17816e34c13609b7e9fd254ba171071))

- **state**: Try a held state lock again every 10 ms
  ([`2620d51`](https://github.com/Toilal/cc-ghostty/commit/2620d5159b4b612f4a72fc233c69197cf59f9605))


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
