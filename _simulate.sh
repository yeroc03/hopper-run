#!/bin/bash
# _simulate.sh: runs a processor by hand the way hopper runs it.
#
# process loads it on its first line of work:
#
#   source "$(dirname "$0")/_simulate.sh"
#
# UNDER HOPPER (HOPPER_ENABLED is 1) it only adds two functions, and process
# runs as it is:
#
#   each_file SCRIPT [arguments]
#       runs SCRIPT FILE OUTDIR [arguments] for every file, in name order.
#       SCRIPT is a file beside process. What it leaves in OUTDIR goes to the
#       output; a file it fails on is left, with SCRIPT's last line as the
#       reason (_each.py does it)
#   notify [--type TYPE] [--urls NAME] TITLE [BODY]
#       a message, sent where the hopper sends its own. TYPE is info, success,
#       warning or failure. One that can't be sent never stops process
#
# BY HAND you give process some samples and a folder for the results:
#
#   ./process SAMPLES OUTPUT [arguments]
#
# and process hands over to this script (exec: this takes its place), which
# plays hopper, in .hoppertest beside process:
#
#   1. it copies the samples into .hoppertest/input (yours are never touched)
#      and sets the variables hopper sets;
#   2. it runs process, on .hoppertest/input and .hoppertest/output, and
#      waits for it;
#   3. it moves what's in .hoppertest/output to OUTPUT, never over a file
#      that's there, and says what became of each file. If process fails,
#      nothing is moved.
#
# Everything stays in .hoppertest to look at until the next run. (SAMPLES can
# be one file.) A processor that isn't bash can't load this: run
# ./_simulate.sh SAMPLES OUTPUT [arguments] instead.

_simulate_here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)

each_file() {
    local script=${1:?each_file: name the script to run for each file}
    shift
    if [[ $script != /* ]]; then
        script=$_simulate_here/$script
    fi
    python3 "$_simulate_here/_each.py" "$HOPPER_JOB_DIR/input" "$HOPPER_JOB_DIR/output" "$script" "$@"
}

notify() {
    hopper notify "$@" || echo "notify: that message wasn't sent" >&2
}

if [[ ${HOPPER_ENABLED:-} == 1 ]]; then
    return 0
fi

if [[ ${BASH_SOURCE[0]} != "$0" ]]; then     # process loaded it: take its place
    exec bash "$_simulate_here/_simulate.sh" "$@"
fi

# -- by hand: this is hopper ------------------------------------------------------

set -euo pipefail
job=$_simulate_here/.hoppertest

stop() { echo "process: $*" >&2; exit 2; }
inside() { [[ $1/ == "$2"/* ]]; }           # inside PATH FOLDER: in it, or the folder itself

if (( $# < 2 )); then
    stop "usage: ./process SAMPLES OUTPUT [arguments]"
fi
if [[ ! -e $1 ]]; then
    stop "there are no samples at $1"
fi
samples=$(realpath "$1")
output=$(realpath -m "$2")
shift 2
if inside "$samples" "$job" || inside "$output" "$job"; then
    stop "SAMPLES and OUTPUT can't be in $job: each run empties it"
fi
if inside "$job" "$samples"; then
    stop "$samples holds this processor: name a folder with only samples in it"
fi
if inside "$output" "$samples"; then
    stop "OUTPUT can't be inside SAMPLES: the results would be samples next time"
fi

# 1. The job folder, as hopper lays it out. Only the workspace stays from run to run.

mkdir -p "$job"
find "$job/" -mindepth 1 -maxdepth 1 ! -name workspace -exec rm -rf {} +
mkdir -p "$job"/{input,output,tmp,held,bin,workspace}
echo '*' > "$job/.gitignore"               # so git never sees it, whatever the repository ignores

# The files hopper would take: no hidden ones, none of the NAS's own.
if [[ -d $samples ]]; then
    (cd "$samples" && find . \( -name '.?*' -o -name '@eaDir' -o -name '#recycle' -o -name '#snapshot' \
        -o -name 'Thumbs.db' -o -name 'desktop.ini' \) -prune -o -type f -print0 |
        xargs -0 -r cp -p --parents --reflink=auto -t "$job/input")
else
    cp -p --reflink=auto "$samples" "$job/input/"
fi

# Each sample by its inode, which a move or a rename keeps: that's how hopper
# knows afterwards which file is which. The link in held/ keeps the inode
# taken, so a new file can't be given a deleted one's.
declare -A arrived                          # inode -> the path the sample arrived at
in_order=()                                 # the inodes, in the order of those paths
while IFS= read -r -d '' path; do
    inode=$(stat -c %i "$job/input/$path")
    arrived[$inode]=$path
    in_order+=("$inode")
    ln "$job/input/$path" "$job/held/$inode" 2> /dev/null || true
done < <(find "$job/input" -type f -printf '%P\0' | sort -z)
if (( ${#in_order[@]} == 0 )); then
    stop "there are no files to process in $samples"
fi

# hopper's command, for notify: it says what it would send.
cat > "$job/bin/hopper" <<'EOF'
#!/bin/bash
if [[ ${1:-} != notify ]]; then
    echo "hopper $*: only hopper notify works when you run a processor by hand" >&2
    exit 2
fi
shift
type=info
to=
while (( $# > 0 )); do
    case $1 in
        --type=*) type=${1#--type=}; shift ;;
        --type)   type=${2:-info}; shift $(( $# > 1 ? 2 : 1 )) ;;
        --urls=*) to=", to ${1#--urls=}"; shift ;;
        --urls)   to=", to ${2:-}"; shift $(( $# > 1 ? 2 : 1 )) ;;
        *)        break ;;
    esac
done
echo "notify ($type$to): ${1:-}${2:+: $2}"
EOF
chmod +x "$job/bin/hopper"

# With sudo (DSM's docker needs it) everything is still yours, and so is what
# process and its tool containers make.
user=${SUDO_UID:-$(id -u)}:${SUDO_GID:-$(id -g)}
yours() { if (( $(id -u) == 0 )); then chown -R "$user" "$@"; fi; }
make_folder() {                             # with the folders above it
    if [[ ! -d $1 ]]; then
        make_folder "$(dirname "$1")" && mkdir "$1" && yours "$1"
    fi
}
yours "$job"

# process runs as that user too, as under hopper, with the Docker socket's group
# so that it can run tool containers. So a container can write in a folder process made.
as_you=()
if (( $(id -u) == 0 )) && [[ ${user%:*} != 0 ]]; then
    as_you=(python3 -c '
import os, sys
uid, gid = map(int, sys.argv[1].split(":"))
groups = [gid]
try:
    groups.append(os.stat("/var/run/docker.sock").st_gid)
except OSError:
    pass
os.setgroups(groups)
os.setgid(gid)
os.setuid(uid)
if os.environ.get("HOME", "/root") in ("", "/root"):
    os.environ["HOME"] = "/tmp"             # docker reads its settings there
try:
    os.execv(sys.argv[2], sys.argv[2:])
except OSError as problem:
    sys.exit(f"process: user {uid} can\u0027t run {sys.argv[2]}: {problem.strerror}")
' "$user")
fi

# 2. process, with what hopper gives it. A HOPPER_ setting of yours isn't passed
# on, as hopper doesn't, but for its library's folder, for a process that uses
# hopper's own move.

library=${HOPPER_LIBRARY_DIR:-}
unset "${!HOPPER_@}"
code=0
(
    export HOPPER_ENABLED=1 HOPPER_NAME=test HOPPER_JOB=test-0001 HOPPER_DRY_RUN=0
    export HOPPER_JOB_DIR=$job HOPPER_WORKSPACE=$job/workspace HOPPER_SCRIPT_DIR=$_simulate_here
    export HOPPER_USER=$user HOPPER_LABEL=hopper.job=test/test-0001 HOPPER_CONTAINER=hopper-test-0001
    export TMPDIR=$job/tmp PATH=$job/bin:$PATH
    if [[ -n $library ]]; then
        export HOPPER_LIBRARY_DIR=$library
    fi
    cd "$job"
    exec "${as_you[@]}" "$_simulate_here/process" "$job/input" "$job/output" "$@"
) || code=$?
yours "$job"

# 3. What hopper would do with it.

tell() { printf '  %-10s  %s\n' "$@"; }     # tell WHAT WHICH
echo
echo "== what hopper would do"
if (( code != 0 )); then
    echo "process exited with $code: nothing is placed, and every file is set aside as it arrived"
    for inode in "${in_order[@]}"; do
        tell "set aside" "${arrived[$inode]}"
    done
    exit "$code"
fi

declare -A reasons                          # a sample's path -> why process left it (.reasons)
if [[ -f $job/.reasons ]]; then
    while IFS=$'\t' read -r path why; do
        if [[ -n $path && -n $why ]]; then
            reasons[$(printf '%b' "$path")]=$(printf '%b' "$why")
        fi
    done < "$job/.reasons"
fi

declare -A still_here                       # inodes that are anywhere in the job folder
while read -r inode; do
    still_here[$inode]=1
done < <(find "$job" \( -path "$job/held" -o -path "$job/workspace" \) -prune -o -type f -printf '%i\n')

make_folder "$output"
declare -A in_output
while IFS= read -r -d '' path; do
    inode=$(stat -c %i "$job/output/$path")
    in_output[$inode]=1
    from=${arrived[$inode]:-}
    if [[ -z $from ]]; then
        note=" (made by process)"
    elif [[ $from != "$path" ]]; then
        note=" (was $from)"
    else
        note=
    fi
    target=$output/$path
    if [[ -f $target ]] && cmp -s "$job/output/$path" "$target"; then
        tell "duplicate" "$path: OUTPUT has it already"
    elif [[ -e $target || -L $target ]] || ! make_folder "$(dirname "$target")" 2> /dev/null; then
        tell "clash" "$path: OUTPUT has something else by that name"
    else
        mv -n "$job/output/$path" "$target"
        tell "placed" "$path$note"
    fi
done < <(find "$job/output" -type f -printf '%P\0' | sort -z)

gone=()
for inode in "${in_order[@]}"; do
    path=${arrived[$inode]}
    if [[ -n ${in_output[$inode]:-} ]]; then
        continue
    elif [[ -n ${still_here[$inode]:-} ]]; then
        tell "set aside" "$path: ${reasons[$path]:-left in the job folder}"
    else
        gone+=("$path")
    fi
done
for path in "${gone[@]}"; do
    tell "consumed" "$path: process deleted it"
done
exit 0
