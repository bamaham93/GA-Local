#!/bin/sh
# Prevent direct pushes to main (advisory hook distributed via pre-commit)
protected_main="refs/heads/main"
protected_master="refs/heads/master"

while read local_ref local_sha remote_ref remote_sha; do
  if [ "$remote_ref" = "$protected_main" ] || [ "$remote_ref" = "$protected_master" ]; then
    echo "ERROR: Direct pushes to '$remote_ref' are blocked by pre-commit. Please open a pull request instead." >&2
    exit 1
  fi
done

exit 0
