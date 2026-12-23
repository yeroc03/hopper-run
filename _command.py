"""_command.py: reads what a hopper gives run, and turns it into one line of bash.

What follows run in HOPPER_PROCESS is

    [GLOB...] 'COMMAND LINE'            *.json 'jq . {file} > {name}'
    [GLOB...] COMMAND [WORDS...]        *.svg rsvg-convert -o {stem}.png {file}
    [GLOB...] SCRIPT [ARGUMENTS...]     *.pdf add-cover --fit

read() makes a Command of it: the globs, the line for bash, and whether the line
is for one file or for one arrival (a top-level folder or file). Everything
that can be wrong with it is found here, before a container is started: a
Problem says what, and what to write instead.

A blank ({file}, {stem} ...) becomes the shell variable of that name, quoted, and
never the text itself, so a file may be called anything. Where it stands decides
how: outside quotes {file} is "$file"; inside double quotes, $file; inside
single quotes it's left alone, as the shell leaves everything there, so
jq '{name}' is jq's. fill() follows bash's quoting far enough to know which.
"""
import re
import shlex
from fnmatch import fnmatchcase

BLANKS = {
    "file": "the file",
    "entry": "the arrival: a top-level folder or file",
    "name": "its name",
    "stem": "its name without the extension",
    "suffix": "the extension, with its dot",
    "dir": "the folder it's in",
    "outdir": "where results go, which is also where the command starts",
}
# move's fields, and the folders process is given: they look right, so they get a reason.
NOT_BLANKS = ("input", "output", "parent", "date", "mtime")

BLANK = re.compile(r"\{(%s)\}" % "|".join(BLANKS))
NOT_BLANK = re.compile(r"\{(%s)(:[^{}]*)?\}" % "|".join(NOT_BLANKS))
VARIABLE = re.compile(r"\$\{?(%s)\b" % "|".join(BLANKS))
WILD = re.compile(r"[*?\[]")
OPERATORS = (">", ">>", "<", "|", "||", "&&", "&", ";", "2>", "2>&1", "(", ")")


class Problem(Exception):
    """What's written can't be run. The message says what to write instead."""


class Command:
    """What run was asked to do."""

    def __init__(self, globs, written, line, each):
        self.globs = globs                  # which files (none: every one)
        self.written = written              # the line as it was written, blanks and all
        self.line = line                    # the line for bash
        self.each = each                    # "file" or "entry"


def read(words, is_script=lambda name: False, scripts="your scripts"):
    """A Command from run's arguments. is_script says whether a name is one of your scripts,
    and scripts what to call them in a message."""
    words = list(words)
    while words and not words[0].strip():
        words.pop(0)
    globs = []
    while words and is_glob(words[0]):
        globs.append(words.pop(0))
    if not words:
        raise Problem(_no_command(globs))
    written = words[0] if len(words) == 1 and re.search(r"\s", words[0]) else _line_of(words, is_script, scripts)
    line, used = fill(written)
    if not used and BLANK.search(written):
        raise Problem(f"{BLANK.search(written).group()} is inside single quotes, where the shell leaves "
                      f"everything alone. Take it out of them, or use double ones: {written}")
    if not used:
        raise Problem(f"the command never says which file: write {{file}} (or {{entry}}) in it: {written}")
    if "file" in used and "entry" in used:
        raise Problem("a command is for each {file} or for each {entry}, not both")
    return Command(globs, written, line, "entry" if "entry" in used else "file")


def is_glob(word):
    """Whether a word names files: it has a wildcard, and no blank (a command always has one)."""
    return bool(WILD.search(word)) and not BLANK.search(word) and not VARIABLE.search(word)


def _no_command(globs):
    if globs and re.search(r"\s", globs[-1]):
        return (f"{globs[-1]!r} was read as a glob, because it has a wildcard and no blank. If it's "
                "the command, write {file} in it")
    if globs:
        return f"there's no command after {' '.join(globs)}"
    return "there's no command: write one after run, such as 'jq . {file} > {name}'"


def _line_of(words, is_script, scripts):
    """The line for a command given word by word: each word is itself, whatever's in it."""
    name, arguments = words[0], words[1:]
    if re.search(r"\s", name):
        raise Problem(f"{name!r} can't be a command's name. If it's the start of the command, a quote "
                      "inside it ended it early: put the whole command in single quotes, and use "
                      "double ones inside")
    if not re.match(r"[\w./+]", name) or "{" in name:
        raise Problem(f"{name!r} can't be a command's name")
    for word in arguments:
        if word in OPERATORS:
            raise Problem(f"a command with {word} in it goes in quotes, all of it")
        _refuse(NOT_BLANK.search(word))
    if not any(BLANK.search(word) for word in arguments):
        if not is_script(name):
            raise Problem(f"{name} isn't one of {scripts}, and as a command it has to say which "
                          "file: write {file} in it")
        arguments = ["{file}", "{outdir}", *arguments]      # what a script is given unless you say
    return " ".join([shlex.quote(name), *map(_as_it_is, arguments)])


def _refuse(wrong):
    if wrong:
        raise Problem(f"{wrong.group()} isn't one of run's blanks. They're "
                      + " ".join("{%s}" % name for name in BLANKS)
                      + ". (If the tool needs it as it is, put it in single quotes)")


def _as_it_is(word):
    """A word quoted so that bash changes nothing in it, its blanks left open."""
    parts, end = [], 0
    for blank in BLANK.finditer(word):
        parts += [word[end:blank.start()], blank.group()]
        end = blank.end()
    parts.append(word[end:])
    return "".join(part if BLANK.fullmatch(part) else shlex.quote(part) for part in parts if part) or "''"


# -- blanks --------------------------------------------------------------------------------------

def fill(text):
    """(the line with its blanks made variables, the blanks it uses).

    One pass over the text, remembering what it's inside: "" (nothing, or a
    $( ) or a ( ) in it), '"' or '`'. A blank written as the shell would, $file or
    ${file%.*}, is left as it is and counts as used."""
    done, used = [], set()
    inside = [""]
    at = 0
    while at < len(text):
        rest = text[at:]
        here = inside[-1]
        take = 1
        if rest[0] == "\\":
            take = 2
        elif rest[0] == "'" and here != '"':
            take = _through(rest, "'", 1, escapes=at > 0 and text[at - 1] == "$")
        elif rest[0] == "#" and here != '"' and (at == 0 or text[at - 1].isspace()):
            take = len(rest.split("\n", 1)[0])          # a comment
        elif rest.startswith("${"):
            take = _closing_brace(rest)
            used.update(VARIABLE.findall(rest[:take]))
        elif rest.startswith("$("):
            take = 2
            inside.append(")")
        elif rest[0] == "(" and here != '"':
            inside.append(")")
        elif rest[0] == ")" and here == ")":
            inside.pop()
        elif rest[0] in "\"`":
            if here == rest[0]:
                inside.pop()
            else:
                inside.append(rest[0])
        elif rest[0] == "$":
            used.update(VARIABLE.findall(rest[:12]) if VARIABLE.match(rest) else ())
        elif rest[0] == "{":
            _refuse(NOT_BLANK.match(rest))
            blank = BLANK.match(rest)
            if blank:
                name = blank.group(1)
                used.add(name)
                done.append(f"${{{name}}}" if here == '"' else f'"${name}"')
                at += blank.end()
                continue
        done.append(rest[:take])
        at += take
    return "".join(done), used


def _through(text, mark, start, escapes=False):
    """How much of text there is up to and with the next mark."""
    at = start
    while at < len(text):
        if escapes and text[at] == "\\":
            at += 2
            continue
        if text[at] == mark:
            return at + 1
        at += 1
    return len(text)


def _closing_brace(text):
    """How long the ${...} at the start of text is."""
    depth = 0
    for at, letter in enumerate(text):
        depth += {"{": 1, "}": -1}.get(letter, 0)
        if letter == "}" and depth == 0:
            return at + 1
    return len(text)


# -- globs ---------------------------------------------------------------------------------------

def match(path, glob):
    """Whether a path names a file the glob means: hopper's rule, as in move and
    cleanup. *.jpg is a name in any folder, CD1/*.jpg a folder and a name in any
    folder, a leading / the top only, ** any number of folders; case is ignored."""
    wanted = [part for part in glob.lower().split("/") if part]
    if not wanted:
        return False
    if not glob.startswith("/"):
        wanted.insert(0, "**")
    return _parts_match(path.lower().split("/"), wanted)


def _parts_match(parts, wanted):
    if not wanted:
        return not parts
    if wanted == ["**"]:
        return bool(parts)                  # Sample/** is what's in Sample, not a file called that
    if wanted[0] == "**":
        return any(_parts_match(parts[skip:], wanted[1:]) for skip in range(len(parts) + 1))
    return bool(parts) and fnmatchcase(parts[0], wanted[0]) and _parts_match(parts[1:], wanted[1:])
