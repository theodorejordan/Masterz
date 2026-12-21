#!/usr/bin/env bash
# Prints the CHANGELOG.md section of a tag (v0.4.0), for the GitHub release notes.
# Fails if pyproject.toml is not at that version or the changelog has no such section.
set -euo pipefail
tag="${1:?usage: release-notes.sh vX.Y.Z}"
version="${tag#v}"

declared=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -n 1)
[ "$declared" = "$version" ] || { echo "pyproject.toml says $declared, the tag says $version" >&2; exit 1; }

notes=$(awk -v t="## $tag " 'index($0, t) == 1 { on = 1; next } /^## / { on = 0 } on' CHANGELOG.md)
[ -n "${notes//[$'\n ']/}" ] || { echo "CHANGELOG.md has no section for $tag" >&2; exit 1; }
printf '%s\n' "$notes"
