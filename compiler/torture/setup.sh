#!/bin/sh
# Fetch GCC's C torture tests, and nothing else of GCC, into a folder that git ignores.
#
#   ./setup.sh                 fetch, or check an earlier download
#   ./setup.sh --dir DIR       put it somewhere else (or set TORTURE_DIR)
#   ./setup.sh --url URL       use another copy of GCC's git repository (or set TORTURE_URL)
#   ./setup.sh --mirror        use GCC's own mirror on GitHub
#
# The version is pinned by its git commit id. Git names every file by a hash of its contents, so a
# download with this commit id has exactly the files of that release, whichever server sent them.
# Nothing from the download is run.
set -eu

VERSION=16.2.0
TAG=releases/gcc-16.2.0
COMMIT=78d4ac73dd391005b895a6148cd9831e28e1208b
URL=${TORTURE_URL:-https://gcc.gnu.org/git/gcc.git}
MIRROR=https://github.com/gcc-mirror/gcc.git
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DIR=${TORTURE_DIR:-$HERE/downloads/gcc-$VERSION}
TESTS=gcc/testsuite/gcc.c-torture/execute

die() { echo "setup: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case $1 in
        --dir) [ $# -ge 2 ] || die "--dir needs a folder"; DIR=$2; shift 2 ;;
        --url) [ $# -ge 2 ] || die "--url needs an address"; URL=$2; shift 2 ;;
        --mirror) URL=$MIRROR; shift ;;
        -h|--help) sed -n '2,11s/^# \{0,1\}//p' "$0"; exit 0 ;;
        *) die "unknown option $1 (try --help)" ;;
    esac
done

command -v git >/dev/null 2>&1 || die "git is not installed"

# No hooks, no symbolic links, no prompts, and no settings from the user's git configuration.
g() {
    GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0 \
        git -c core.hooksPath=/dev/null -c core.symlinks=false -c core.autocrlf=false \
            -c advice.detachedHead=false -c gc.auto=0 -c maintenance.auto=false "$@"
}

# True if folder $1 is the pinned commit and no test file was changed, added or removed.
complete() {
    [ -d "$1/.git" ] || return 1
    [ "$(g -C "$1" rev-parse HEAD 2>/dev/null)" = "$COMMIT" ] || return 1
    changes=$(GIT_NO_LAZY_FETCH=1 g -C "$1" status --porcelain 2>/dev/null) || return 1
    [ -z "$changes" ] && [ -f "$1/COPYING" ] && [ -d "$1/$TESTS" ]
}

report() {
    count=$(find "$DIR/$TESTS" -name '*.c' | wc -l | tr -d ' ')
    size=$(du -sh "$DIR" | cut -f1 | tr -d ' ')
    echo "setup: $1: GCC $VERSION, commit $COMMIT"
    echo "setup: $count C files in $DIR/$TESTS ($size on disk)"
}

if [ -e "$DIR" ]; then
    if complete "$DIR"; then
        report "already here, checked"
        exit 0
    fi
    die "$DIR exists but is not an unchanged copy of GCC $VERSION.
setup: Delete that folder and run this script again."
fi

PART=$DIR.partial
if [ -e "$PART" ]; then
    [ -f "$PART/.torture-setup" ] || die "$PART exists and was not made by this script. Move it away."
    echo "setup: removing an unfinished earlier download"
    rm -rf "$PART"
fi
mkdir -p "$PART"
: > "$PART/.torture-setup"

echo "setup: fetching the C torture tests of GCC $VERSION ($TAG)"
echo "setup: from $URL"
g -C "$PART" init -q
echo .torture-setup >> "$PART/.git/info/exclude"
g -C "$PART" remote add origin "$URL"
g -C "$PART" config remote.origin.promisor true
g -C "$PART" config remote.origin.partialclonefilter blob:none
# The tests, and the licence files at the top of GCC's source.
g -C "$PART" sparse-checkout set --no-cone "/$TESTS/" '/COPYING*'

offline() {
    die "the download failed; git's message is above.
setup: No network? Connect and run this script again. Server busy? Try --mirror.
setup: Nothing was installed."
}
g -C "$PART" fetch -q --depth 1 --filter=blob:none origin "$COMMIT" || offline
g -C "$PART" checkout -q --detach "$COMMIT" || offline

complete "$PART" || die "the download is not the expected commit. Nothing was installed."
mv "$PART" "$DIR"
report "done"
