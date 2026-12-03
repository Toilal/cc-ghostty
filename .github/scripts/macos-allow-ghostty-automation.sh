#!/bin/bash
# Lets the CI runner's processes drive Ghostty through AppleScript without macOS's
# Automation prompt, which nobody can answer on a runner: Apple Events grants for
# com.mitchellh.ghostty, written to both TCC databases the way GitHub's runner
# images pre-approve osascript for Finder and System Events (SIP is off there).
set -euo pipefail

now=$(date +%s)
clients=(
  /usr/bin/osascript
  /bin/bash
  /bin/zsh
  /opt/hca/hosted-compute-agent
  /usr/local/opt/runner/provisioner/provisioner
)
for db in "$HOME/Library/Application Support/com.apple.TCC/TCC.db" \
          "/Library/Application Support/com.apple.TCC/TCC.db"; do
  for client in "${clients[@]}"; do
    values="'kTCCServiceAppleEvents','$client',1,2,0,1,NULL,NULL,0,'com.mitchellh.ghostty',NULL,NULL,$now,NULL,NULL,'UNUSED',$now"
    sudo sqlite3 "$db" "INSERT OR REPLACE INTO access VALUES($values);"
  done
done
echo "Apple Events to Ghostty allowed for: ${clients[*]}"
