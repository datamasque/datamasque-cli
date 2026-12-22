#!/usr/bin/env bash
# Prints the requirement that installs `datamasque-python` from a branch of its repository,
# for work between releases, when the client that `dm` needs may not be on PyPI.
#
# Takes the first branch of the client repository that exists:
#   1. `CLIENT_HEAD_REF`, the branch of this change (default: the current branch);
#   2. `CLIENT_BASE_REF`, the branch that this change merges into, when set;
#   3. `main`.
#
# The requirement goes to stdout, pinned to the commit.
# The branch and the commit go to stderr, so that a CI job log names them.
set -euo pipefail

# The tests point this at a local repository.
CLIENT_REPOSITORY="${CLIENT_REPOSITORY:-https://github.com/datamasque/datamasque-python}"

head_ref="${CLIENT_HEAD_REF:-$(git branch --show-current 2>/dev/null || true)}"
base_ref="${CLIENT_BASE_REF:-}"

for branch in "$head_ref" "$base_ref" main; do
    [ -n "$branch" ] || continue
    # `git ls-remote` takes a pattern, so keep only the ref with exactly this name.
    commit="$(
        git ls-remote --heads "$CLIENT_REPOSITORY" "refs/heads/$branch" |
            awk -v ref="refs/heads/$branch" '$2 == ref { print $1 }'
    )"
    if [ -n "$commit" ]; then
        echo "datamasque-python: branch $branch, commit $commit" >&2
        echo "datamasque-python @ git+$CLIENT_REPOSITORY@$commit"
        exit 0
    fi
done

echo "datamasque-python: no branch found in $CLIENT_REPOSITORY" >&2
exit 1
