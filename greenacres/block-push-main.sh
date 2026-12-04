#!/bin/sh
# Prevent direct pushes to main (advisory hook distributed via pre-commit)
#
# pre-commit consumes the ref list git sends on stdin, so under pre-commit the
# target ref arrives as PRE_COMMIT_REMOTE_BRANCH instead. Reading only stdin
# made this hook a no-op. Keep the stdin path so the script still works when
# wired up as a plain .git/hooks/pre-push.

check_ref() {
  case "$1" in
    refs/heads/main | refs/heads/master)
      echo "ERROR: Direct pushes to '$1' are blocked. Please open a pull request instead." >&2
      exit 1
      ;;
  esac
}

if [ -n "${PRE_COMMIT_REMOTE_BRANCH:-}" ]; then
  check_ref "$PRE_COMMIT_REMOTE_BRANCH"
else
  while read -r local_ref local_sha remote_ref remote_sha; do
    check_ref "$remote_ref"
  done
fi

exit 0
