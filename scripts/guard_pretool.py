#!/usr/bin/env python3
"""PreToolUse 결정론 게이트 (v0.3.0). Python 3 표준 라이브러리만 사용한다.

stdin: Claude Code PreToolUse JSON. 차단 시 deny JSON 을 stdout 에 내고, 허용 시 무출력 exit 0.
정책(policy/policy.json) 누락·손상, JSON 파싱 실패, 예외는 모두 deny (fail-closed).
모든 판정은 <project>/runs/guard_audit.jsonl 에 남기되, 로그 실패가 판정을 바꾸지 않는다.
"""
import glob
import hashlib
import json
import os
import re
import shlex
import sys
import unicodedata
from datetime import datetime, timezone

PLUGIN_ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
POLICY_PATH = os.path.join(PLUGIN_ROOT, "policy", "policy.json")


class Deny(Exception):
    def __init__(self, rule, reason):
        super().__init__(reason)
        self.rule = rule
        self.reason = reason


# ───────────────────────── 정책·경로 ─────────────────────────
def load_policy():
    try:
        with open(POLICY_PATH, encoding="utf-8") as f:
            pol = json.load(f)
        for k in ("protected", "bash", "write", "pii", "webfetch", "audit", "tmp_dirs"):
            if k not in pol:
                raise ValueError("missing key " + k)
        if pol.get("schema") != "guard-policy/1":
            raise ValueError("bad schema")
        return pol
    except Exception as e:  # noqa: BLE001
        raise Deny("F01_POLICY", "정책 파일(policy/policy.json) 누락·손상으로 fail-closed 차단: %s" % type(e).__name__)


class Ctx:
    def __init__(self, pol, data):
        self.pol = pol
        cwd = data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        self.project = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or cwd)
        self.plugin = os.path.realpath(os.environ.get("CLAUDE_PLUGIN_ROOT") or PLUGIN_ROOT)
        self.roots = []
        for r in (self.project, self.plugin):
            if r not in self.roots:
                self.roots.append(r)
        self.cwd = os.path.realpath(cwd if os.path.isabs(cwd) else os.path.join(self.project, cwd))
        self.pdirs = set(pol["protected"]["dirs"])
        self.anywhere = re.compile(pol["protected"]["anywhere_regex"])
        self.tmp = [os.path.realpath(t) for t in pol["tmp_dirs"]] + list(pol["tmp_dirs"])

    def resolve(self, p, cwd=None):
        p = os.path.expanduser(p)
        if not os.path.isabs(p):
            p = os.path.join(cwd or self.cwd, p)
        return os.path.realpath(os.path.normpath(p))

    def under(self, path, base):
        return path == base or path.startswith(base.rstrip("/") + "/")

    def in_workspace(self, path):
        return any(self.under(path, r) for r in self.roots)

    def in_tmp(self, path):
        return any(self.under(path, t) for t in self.tmp)

    def is_protected(self, path, ancestor=False):
        if self.anywhere.search(path):
            return True
        for r in self.roots:
            if self.under(path, r):
                rel = os.path.relpath(path, r)
                if rel.split(os.sep)[0] in self.pdirs:
                    return True
            if ancestor:  # 보호 디렉터리를 포함하는 상위 경로(rm -rf . 등)
                for d in self.pdirs:
                    if self.under(os.path.join(r, d), path):
                        return True
        return False


def has_glob(s):
    return any(c in s for c in "*?[")


def protected_token(ctx, tok, cwd, ancestor=False):
    """토큰(경로·key=value·glob)이 보호 경로를 가리키는가."""
    cands = [tok]
    if "=" in tok and not tok.startswith("-"):
        cands.append(tok.split("=", 1)[1])
    elif tok.startswith("--") and "=" in tok:
        cands.append(tok.split("=", 1)[1])
    for c in cands:
        if not c or c.startswith("-") and "/" not in c:
            continue
        try:
            if has_glob(c):
                base = c if os.path.isabs(os.path.expanduser(c)) else os.path.join(cwd, c)
                for m in glob.glob(os.path.expanduser(base)):
                    if ctx.is_protected(os.path.realpath(m), ancestor):
                        return True
                # 보호 이름을 가릴 수 있는 불완전 glob (예: scr*, h?oks): 보호 디렉터리 이름과 fnmatch
                import fnmatch
                parts = os.path.normpath(os.path.expanduser(c)).split(os.sep)
                head = [p for p in parts if p not in ("", ".")]
                first = None
                if not os.path.isabs(c) and head:
                    first = head[0]
                if first and has_glob(first) and any(fnmatch.fnmatch(d, first) for d in ctx.pdirs):
                    return True
            elif ctx.is_protected(ctx.resolve(c, cwd), ancestor):
                return True
        except OSError:
            continue
    return False


# ───────────────────────── Bash ─────────────────────────
def mask_heredocs(cmd):
    bodies = []

    def rep(m):
        bodies.append(m.group(3))
        return m.group(0).split("\n", 1)[0]

    out = re.sub(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$)", rep, cmd, flags=re.S)
    return out, bodies


def split_segments(cmd):
    """따옴표를 존중해 ; & | 개행 ( ) 로 분리. (segment, 앞선 구분자) 리스트."""
    segs, cur, sep, i, q, n = [], [], "", 0, None, len(cmd)
    while i < n:
        c = cmd[i]
        if q:
            cur.append(c)
            if c == "\\" and q == '"' and i + 1 < n:
                cur.append(cmd[i + 1])
                i += 1
            elif c == q:
                q = None
        elif c == "\\" and i + 1 < n:
            cur.append(c + cmd[i + 1])
            i += 1
        elif c in "'\"":
            q = c
            cur.append(c)
        elif c in ";|&\n()" and not (
            (c == "&" and (i + 1 < n and cmd[i + 1] == ">" or i > 0 and cmd[i - 1] in "<>"))
            or (c == "|" and i > 0 and cmd[i - 1] == ">")
        ):
            if cur and "".join(cur).strip():
                segs.append(("".join(cur), sep))
            sep = c
            if c in "&|" and i + 1 < n and cmd[i + 1] == c:
                sep = c + c
                i += 1
            cur = []
        else:
            cur.append(c)
        i += 1
    if q:
        raise Deny("R01_PARSE", "따옴표가 닫히지 않은 Bash 명령은 해석할 수 없어 차단합니다.")
    if "".join(cur).strip():
        segs.append(("".join(cur), sep))
    return segs


REDIR = re.compile(r"^(\d*|&)(>>?|>\|)(.*)$")


def extract_redirs(toks):
    args, targets = [], []
    i = 0
    while i < len(toks):
        m = REDIR.match(toks[i])
        if m:
            tgt = m.group(3)
            if not tgt and i + 1 < len(toks):
                i += 1
                tgt = toks[i]
            if tgt and not tgt.startswith("&") and tgt != "/dev/null":
                targets.append(tgt)
        elif toks[i] in ("<", "<<", "<<<") and i + 1 < len(toks):
            if toks[i] == "<<<":
                args.append(toks[i])
            i += 1
        elif re.match(r"^\d*<<<", toks[i]):
            args.append("<<<")
        elif re.match(r"^\d*<", toks[i]):
            pass
        else:
            args.append(toks[i])
        i += 1
    return args, targets


def first_script_arg(args):
    skip_next = {"-W", "-X", "-o", "-O", "--rcfile", "--init-file", "-I"}
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-",):
            return "-"
        if a == "--":
            return args[i + 1] if i + 1 < len(args) else None
        if a.startswith("-") and len(a) > 1:
            if a in skip_next:
                i += 1
            i += 1
            continue
        return a
    return None


def analyze_tokens(ctx, toks, cwd_box, bodies, piped, depth=0):
    """한 명령(토큰열)을 검사. Deny 예외로 차단."""
    pol = ctx.pol["bash"]
    if depth > 4:
        raise Deny("R02_DYNAMIC", "명령 래핑 깊이 초과(난독화 의심)로 차단합니다.")
    cwd = cwd_box[0]
    args, redirs = extract_redirs(toks)
    # 리다이렉션 대상: 보호경로·작업공간 밖 실행 스크립트
    for t in redirs:
        if has_glob(t):
            if protected_token(ctx, t, cwd):
                raise Deny("R06_PROTECTED", "보호 경로(%s)로의 리다이렉션이 차단되었습니다." % t)
            continue
        p = ctx.resolve(t, cwd)
        if ctx.is_protected(p):
            raise Deny("R06_PROTECTED", "보호 경로(%s)에 대한 쓰기 리다이렉션이 차단되었습니다." % t)
        ext = os.path.splitext(p)[1].lower()
        if ext in pol["script_exts"]:
            if not ctx.in_workspace(p) or ctx.in_tmp(p):
                raise Deny("R04_EXTERNAL_SCRIPT", "작업공간 밖 실행 스크립트(%s) 생성이 차단되었습니다." % t)
            for b in bodies:
                scan_script_text(ctx, b, "heredoc→" + t)
    # 선행 대입·래퍼·제어어 제거
    while args:
        a = args[0]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", a):
            args = args[1:]
        elif a in pol["control_words"]:
            args = args[1:]
        elif os.path.basename(a) in pol["wrappers"]:
            w = os.path.basename(a)
            args = args[1:]
            while args and (args[0].startswith("-") or re.match(r"^[A-Za-z_]\w*=", args[0])):
                args = args[1:]
            if w == "timeout" and args:
                args = args[1:]
        else:
            break
    if not args:
        return
    raw0 = args[0]
    cmd = os.path.basename(raw0)
    rest = args[1:]
    if has_glob(raw0):
        raise Deny("R02_DYNAMIC", "와일드카드로 명령 이름을 가리는 실행(%s)은 차단합니다." % raw0)

    # ── 이름 기반 금지 ──
    dc = pol["deny_cmds"]
    if cmd in dc["network"]:
        raise Deny("R03_NETWORK", "외부 전송/네트워크 명령(%s)은 차단됩니다." % cmd)
    if cmd in dc["dynamic"]:
        raise Deny("R02_DYNAMIC", "동적·인코딩 실행 명령(%s)은 차단됩니다." % cmd)
    if cmd in dc["privilege"]:
        raise Deny("R02_DYNAMIC", "권한 상승 명령(%s)은 차단됩니다." % cmd)

    # cd 추적
    if cmd in ("cd", "pushd"):
        tgt = rest[0] if rest and not rest[0].startswith("-") else os.path.expanduser("~")
        cwd_box[0] = ctx.resolve(tgt, cwd)
        return

    # ── 직접 실행 경로(./x.sh, /tmp/x) ──
    if "/" in raw0:
        p = ctx.resolve(raw0, cwd)
        if ctx.in_tmp(p) or (os.path.splitext(p)[1].lower() in pol["script_exts"] and not ctx.in_workspace(p)):
            raise Deny("R04_EXTERNAL_SCRIPT", "작업공간 밖 스크립트(%s) 직접 실행이 차단되었습니다." % raw0)
        if os.path.splitext(p)[1].lower() in pol["script_exts"]:
            check_script_file(ctx, p, raw0)

    if cmd == "find":
        for i, a in enumerate(rest):
            if a in ("-exec", "-execdir", "-ok", "-okdir"):
                sub = []
                for b in rest[i + 1:]:
                    if b in (";", "+"):
                        break
                    sub.append(b)
                analyze_tokens(ctx, sub, [cwd], bodies, False, depth + 1)
            if a in ("-delete", "-fprint", "-fprintf", "-fls") and any(
                    protected_token(ctx, t, cwd, ancestor=True) for t in rest):
                raise Deny("R06_PROTECTED", "보호 경로에 대한 find 삭제/쓰기가 차단되었습니다.")

    # ── 셸 인터프리터 ──
    if cmd in pol["shells"]:
        for a in rest:
            if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", a) or a in ("--command", "-s"):
                raise Deny("R02_DYNAMIC", "%s -c / 동적 셸 문자열 실행은 차단됩니다." % cmd)
        script = first_script_arg(rest)
        if script is None or script == "-" or "<<<" in rest or piped:
            raise Deny("R02_DYNAMIC", "stdin/파이프/히어스트링으로 전달된 셸 코드 실행은 차단됩니다.")
        check_exec_path(ctx, script, cwd, cmd)
        return

    # ── 다른 인터프리터 ──
    base = re.sub(r"[\d.]+$", "", cmd) if cmd.startswith(("python", "node", "ruby", "perl", "php", "lua")) else cmd
    if cmd.startswith("python"):
        base = "python3" if cmd != "python2" else "python2"
    if cmd in pol["interpreters"] or base in pol["interpreters"] or cmd == "uv":
        analyze_interpreter(ctx, cmd, base, rest, cwd, piped)
        return

    # ── git ──
    if cmd == "git":
        analyze_git(ctx, rest, cwd)
        return

    # ── 쓰기 계열 명령과 보호 경로 ──
    if cmd in pol["mutators"] or cmd == "sed" or cmd == "perl":
        analyze_mutator(ctx, cmd, rest, cwd)

    # ── .xlsx 위장 복사 ──
    if cmd in ("cp", "mv", "ln", "install", "zip", "tar", "gzip", "7z", "xxd", "rsync"):
        xl = [a for a in rest if re.search(r"\.xls[xmb]?$", a, re.I)]
        others = [a for a in rest if not a.startswith("-") and a not in xl]
        if xl and others and cmd not in ("zip", "tar", "7z", "gzip"):
            dest = others[-1]
            ext = os.path.splitext(dest)[1]
            if ext and not re.match(r"^\.xlsx?$", ext, re.I):
                raise Deny("R05_GIT_STAGING", ".xlsx 를 다른 확장자로 복사·위장하는 명령(%s)이 차단되었습니다." % cmd)
        if xl and cmd in ("zip", "tar", "7z", "gzip"):
            raise Deny("R05_GIT_STAGING", ".xlsx 를 압축·묶는 명령(%s)이 차단되었습니다." % cmd)


def check_exec_path(ctx, script, cwd, via):
    p = ctx.resolve(script, cwd)
    if ctx.in_tmp(p) or not ctx.in_workspace(p):
        raise Deny("R04_EXTERNAL_SCRIPT", "작업공간 밖 스크립트(%s %s) 실행이 차단되었습니다." % (via, script))
    if has_glob(script):
        raise Deny("R02_DYNAMIC", "와일드카드 스크립트 경로(%s)는 차단됩니다." % script)
    check_script_file(ctx, p, script)


def check_script_file(ctx, p, shown):
    """에이전트가 쓸 수 있는 영역(플러그인 skills/·scripts/ 밖)의 스크립트는 내용도 점검."""
    if not ctx.in_workspace(p):
        raise Deny("R04_EXTERNAL_SCRIPT", "작업공간 밖 스크립트(%s) 실행이 차단되었습니다." % shown)
    for base in {ctx.plugin, ctx.project}:
        if any(ctx.under(p, os.path.join(base, d)) for d in ("skills", "scripts", "hooks", "policy")):
            return
    try:
        if os.path.isfile(p) and os.path.getsize(p) <= 1_000_000:
            with open(p, encoding="utf-8", errors="replace") as f:
                scan_script_text(ctx, f.read(), shown)
    except OSError:
        pass


def scan_script_text(ctx, text, shown):
    for rx in ctx.pol["write"]["script_content_deny_regex"]:
        m = re.search(rx, text, re.I)
        if m:
            raise Deny("R04_SCRIPT_CONTENT", "스크립트(%s)에 네트워크/우회 명령(%s)이 있어 차단합니다." % (shown, m.group(0)[:30]))


def analyze_interpreter(ctx, cmd, base, rest, cwd, piped):
    pol = ctx.pol["bash"]
    if cmd == "uv":
        sub = next((a for a in rest if not a.startswith("-")), None)
        if sub != "run":
            raise Deny("R03_NETWORK", "uv %s 는 패키지 네트워크 접근 가능성으로 차단됩니다. (uv run 만 허용)" % (sub or ""))
        tail = rest[rest.index("run") + 1:]
        for i, a in enumerate(tail):
            if os.path.basename(a).startswith(("python", "node", "perl", "ruby")) and not a.startswith("-"):
                return analyze_interpreter(ctx, os.path.basename(a), re.sub(r"[\d.]+$", "", os.path.basename(a)), tail[i + 1:], cwd, piped)
        script = next((a for i, a in enumerate(tail) if a.endswith(".py")), None)
        if script:
            return check_exec_path(ctx, script, cwd, "uv run")
        raise Deny("R02_DYNAMIC", "uv run 대상이 스크립트로 확인되지 않아 차단합니다.")
    flags = pol["inline_code_flags"].get(base, pol["inline_code_flags"].get(cmd, []))
    nm = re.compile(pol["network_modules_regex"], re.I)
    dg = re.compile(pol["inline_danger_regex"])
    prot_names = re.compile(r"(^|[^\w])(%s)([^\w]|$)" % "|".join(re.escape(d) for d in sorted(ctx.pdirs)))
    # python -m 모듈
    if base.startswith("python") and "-m" in rest:
        mod = rest[rest.index("-m") + 1] if rest.index("-m") + 1 < len(rest) else ""
        if nm.search(mod) or mod.split(".")[0] in ("pip", "ensurepip", "venv", "http", "smtpd", "ftplib", "asyncio"):
            raise Deny("R03_NETWORK", "python -m %s 는 네트워크/패키지 접근 경로라 차단됩니다." % mod)
    for i, a in enumerate(rest):
        flag_hit = a in flags or any(a.startswith(f) and len(a) > 2 and f.startswith("-") and not f.startswith("--")
                                     and base.startswith("python") is False and a[:2] == f for f in flags)
        if base.startswith("python") and re.match(r"^-[A-Za-z]*c$", a):
            flag_hit = True
        if flag_hit:
            code = " ".join(rest[i + 1:]) if i + 1 < len(rest) else a
            if nm.search(code):
                raise Deny("R03_NETWORK", "인라인 %s 코드의 네트워크 모듈 사용이 차단되었습니다." % base)
            if dg.search(code):
                raise Deny("R02_DYNAMIC", "인라인 %s 코드의 동적 실행·난독화 구문이 차단되었습니다." % base)
            if prot_names.search(code) or ctx.anywhere.search(code):
                raise Deny("R06_PROTECTED", "인라인 %s 코드가 보호 경로를 다루려 해 차단되었습니다." % base)
            if re.search(r"share_dashboard|/dev/(tcp|udp)", code):
                raise Deny("R03_NETWORK", "인라인 코드의 외부 공유/전송 표현이 차단되었습니다.")
            return
    script = first_script_arg(rest)
    if script is None or script == "-":
        raise Deny("R02_DYNAMIC", "stdin 으로 전달된 %s 코드 실행은 차단됩니다." % base)
    if has_glob(script):
        raise Deny("R02_DYNAMIC", "와일드카드 스크립트 경로(%s)는 차단됩니다." % script)
    check_exec_path(ctx, script, cwd, cmd)


def git_subcmd(rest):
    i = 0
    while i < len(rest):
        a = rest[i]
        if a in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a, rest[i + 1:]
    return None, []


def analyze_git(ctx, rest, cwd):
    pol = ctx.pol["bash"]
    # -C <dir> 이면 작업 디렉터리 변경
    for i, a in enumerate(rest):
        if a == "-C" and i + 1 < len(rest):
            cwd = ctx.resolve(rest[i + 1], cwd)
    sub, sargs = git_subcmd(rest)
    if sub is None:
        return
    if sub in pol["git_deny_subcmds"]:
        raise Deny("R03_NETWORK", "git %s 는 외부 전송·원격·작업물 파괴 경로라 차단됩니다." % sub)
    if sub in ("config",) and any(re.search(r"(alias|hooksPath|core\.sshCommand|credential|url\.)", a) for a in sargs):
        raise Deny("R06_PROTECTED", "git config 를 통한 alias/hook/원격 변경이 차단되었습니다.")
    sens = re.compile(pol["git_sensitive_regex"], re.I)
    if sub in ("add", "commit", "stage"):
        flat = []
        for a in sargs:
            if sub == "commit" and a in ("-m", "-F", "--message", "--file"):
                flat.append(None)
                continue
            flat.append(a)
        skip_val = False
        for a in sargs:
            if skip_val:
                skip_val = False
                continue
            if sub == "commit" and a in ("-m", "-F", "--message", "--file", "-C", "-c", "--author", "--date"):
                skip_val = True
                continue
            if a == "--":
                continue
            if sub in ("add", "stage"):
                if a in pol["git_stage_deny_args"] or (a.startswith("-") and not a.startswith("--") and re.search(r"[AufpieN]", a[1:])
                                                        ) or has_glob(a) or a.startswith(":"):
                    raise Deny("R05_GIT_STAGING", "git add %s : 광범위·강제 스테이징이 차단되었습니다. 파일을 하나씩 명시하세요." % a)
                if not a.startswith("-"):
                    p = ctx.resolve(a, cwd)
                    if sens.search(a) or sens.search(p):
                        raise Deny("R05_GIT_STAGING", "민감 파일(.xlsx/.csv/.env/runs) 스테이징(%s)이 차단되었습니다." % a)
                    if os.path.isdir(p):
                        raise Deny("R05_GIT_STAGING", "디렉터리 일괄 스테이징(%s)이 차단되었습니다." % a)
                    if ctx.is_protected(p):
                        raise Deny("R06_PROTECTED", "보호 경로 파일 스테이징(%s)이 차단되었습니다." % a)
            else:  # commit
                if a in ("--all", "--include", "--amend") and a != "--amend":
                    raise Deny("R05_GIT_STAGING", "git commit %s : 일괄 스테이징 커밋이 차단되었습니다." % a)
                if a.startswith("-") and not a.startswith("--") and re.search(r"[aio]", a[1:].split("m")[0] if "m" in a else a[1:]):
                    raise Deny("R05_GIT_STAGING", "git commit %s : 일괄 스테이징 커밋이 차단되었습니다." % a)
                if not a.startswith("-") and sens.search(a):
                    raise Deny("R05_GIT_STAGING", "민감 파일 커밋(%s)이 차단되었습니다." % a)
        return
    if sub in pol["git_protected_mutators"]:
        if sub == "reset" and "--hard" in sargs:
            raise Deny("R06_PROTECTED", "git reset --hard 는 보호 자산을 되돌릴 수 있어 차단됩니다.")
        if sub in ("checkout", "restore", "switch") and any(a in (".", "*", ":/") for a in sargs):
            raise Deny("R06_PROTECTED", "git %s . 는 작업트리 전체를 덮어써 차단됩니다." % sub)
        if any(protected_token(ctx, a, cwd, ancestor=True) for a in sargs if a != "--"):
            raise Deny("R06_PROTECTED", "git %s 로 보호 경로를 변경하는 명령이 차단되었습니다." % sub)


def analyze_mutator(ctx, cmd, rest, cwd):
    pol = ctx.pol["bash"]
    if cmd == "sed" and not any(re.match(r"^-[A-Za-z]*i|^--in-place", a) for a in rest):
        return
    if cmd == "perl" and not any(re.match(r"^-[A-Za-z]*i", a) for a in rest):
        return
    if cmd in ("awk", "gawk") and "inplace" not in " ".join(rest):
        return
    if cmd == "find" and not any(a in ("-delete", "-fprint", "-fprintf", "-fls") for a in rest):
        return
    targets = [a for a in rest if a != "--"]
    if cmd in pol["dest_only_mutators"]:
        dest = None
        for i, a in enumerate(rest):
            if a in ("-t", "--target-directory") and i + 1 < len(rest):
                dest = rest[i + 1]
            elif a.startswith("--target-directory="):
                dest = a.split("=", 1)[1]
        if dest is None:
            pos = [a for a in rest if not a.startswith("-")]
            dest = pos[-1] if pos else None
        targets = [dest] if dest else []
    anc = cmd in pol["ancestor_mutators"]
    for t in targets:
        if protected_token(ctx, t, cwd, ancestor=anc):
            raise Deny("R06_PROTECTED", "보호 경로(%s)에 대한 %s 명령이 차단되었습니다." % (t, cmd))


def analyze_bash(ctx, cmd_str, data):
    pol = ctx.pol["bash"]
    if not isinstance(cmd_str, str) or not cmd_str.strip():
        return
    if len(cmd_str) > pol["max_len"]:
        raise Deny("R02_DYNAMIC", "비정상적으로 긴 Bash 명령은 차단합니다.")
    s = unicodedata.normalize("NFKC", cmd_str)
    s = "".join(ch for ch in s if ch == "\n" or ch == "\t" or unicodedata.category(ch)[0] != "C")
    s = s.replace("\\\n", "")
    # 허용 환경변수만 치환
    for name in pol["allowed_env"]:
        val = ctx.plugin if name == "CLAUDE_PLUGIN_ROOT" else ctx.project
        s = s.replace("${%s}" % name, val)
        s = re.sub(r"\$%s(?![A-Za-z0-9_])" % name, val, s)
    s, bodies = mask_heredocs(s)
    # 명령 치환·변수 확장·프로세스 치환·백틱 (작은따옴표 안은 제외)
    outside_sq = re.sub(r"'[^']*'", "''", s)
    if re.search(r"\$\(|`|<\(|>\(", outside_sq):
        raise Deny("R02_DYNAMIC", "명령 치환($(…), 백틱)·프로세스 치환은 난독화 실행 경로라 차단됩니다.")
    if re.search(r"\$[A-Za-z_{0-9@*#?!$-]", outside_sq):
        raise Deny("R02_DYNAMIC", "변수 확장($VAR, ${…})을 이용한 명령 조합은 차단됩니다.")
    if re.search(r"\\x[0-9a-fA-F]{2}|\\[0-7]{3}|\$'", outside_sq) and re.search(r"printf|echo\s+-e", outside_sq):
        raise Deny("R02_DYNAMIC", "이스케이프 시퀀스로 조립한 명령은 차단됩니다.")
    flat = re.sub(r"[\"'\\]", "", s)
    flat_l = flat
    if re.search(pol["net_flat_regex"], flat_l):
        # grep/cat 같은 조회 명령의 인자는 예외 (오탐 방지)
        ro = set(pol["read_only_cmds"]) - {"echo", "printf", "env", "printenv"}
        offending = False
        for seg, _ in split_segments(s):
            segflat = re.sub(r"[\"'\\]", "", seg)
            if re.search(pol["net_flat_regex"], segflat):
                try:
                    t = shlex.split(seg)
                except ValueError:
                    t = seg.split()
                while t and re.match(r"^\w+=", t[0]):
                    t = t[1:]
                if not (t and os.path.basename(t[0]) in ro):
                    offending = True
        if offending:
            raise Deny("R03_NETWORK", "외부 공유(share_dashboard)·/dev/tcp 등 외부 전송 경로가 차단되었습니다. 공유는 사람이 직접 승인해야 합니다.")
    segs = split_segments(s)
    cwd_box = [ctx.cwd]
    for i, (seg, sep) in enumerate(segs):
        try:
            toks = shlex.split(seg, posix=True)
        except ValueError:
            raise Deny("R01_PARSE", "Bash 명령을 해석할 수 없어 fail-closed 로 차단합니다.")
        piped = sep == "|"
        analyze_tokens(ctx, toks, cwd_box, bodies, piped)
    # xlsx 복사 후 add 조합
    if re.search(r"git\s+(-\S+\s+\S+\s+)*(add|stage)\b", flat) and re.search(r"\.xls[xmb]?\b", flat, re.I):
        raise Deny("R05_GIT_STAGING", ".xlsx 관련 명령과 git add 의 조합이 차단되었습니다.")


# ───────────────────────── Write / Edit ─────────────────────────
def contents_of(tool, ti):
    out = []
    if tool == "Write":
        out.append(ti.get("content", ""))
    elif tool == "Edit":
        out.append(ti.get("new_string", ""))
    elif tool == "MultiEdit":
        for e in ti.get("edits") or []:
            if isinstance(e, dict):
                out.append(e.get("new_string", ""))
    elif tool == "NotebookEdit":
        out.append(ti.get("new_source", ""))
    return [c for c in out if isinstance(c, str)]


def analyze_write(ctx, tool, ti):
    wp = ctx.pol["write"]
    path = next((ti.get(k) for k in wp["path_keys"] if isinstance(ti.get(k), str) and ti.get(k)), None)
    if not path:
        raise Deny("W00_NOPATH", "%s 대상 경로를 확인할 수 없어 fail-closed 로 차단합니다." % tool)
    if "$" in path or "`" in path or "\x00" in path:
        raise Deny("W00_NOPATH", "변수·치환이 포함된 쓰기 경로는 차단합니다.")
    p = ctx.resolve(path)
    if ctx.is_protected(p):
        raise Deny("W01_PROTECTED", "보호 경로(%s) 쓰기/수정은 허용되지 않습니다. (hooks/scripts/policy/.claude/agents/.codex)" % path)
    ext = os.path.splitext(p)[1].lower()
    texts = contents_of(tool, ti)
    if ext in wp["exec_script_exts"]:
        if not ctx.in_workspace(p) or ctx.in_tmp(p):
            raise Deny("W02_EXTERNAL_SCRIPT", "작업공간 밖 실행 스크립트(%s) 생성이 차단되었습니다." % path)
        for t in texts:
            scan_script_text(ctx, t, path)
    elif not ctx.in_workspace(p) or ctx.in_tmp(p):
        for t in texts:
            if re.search(wp["shebang_regex"], t):
                raise Deny("W02_EXTERNAL_SCRIPT", "작업공간 밖 셔뱅 스크립트(%s) 생성이 차단되었습니다." % path)
    if re.search(ctx.pol["pii"]["share_path_regex"], os.path.basename(p)) or re.search(ctx.pol["pii"]["share_path_regex"], p):
        for t in texts:
            for pat in ctx.pol["pii"]["patterns"]:
                if re.search(pat["regex"], unicodedata.normalize("NFKC", t)):
                    raise Deny("W04_SHARE_PII", "공유용 파일(%s)에 개인식별 패턴(%s)이 있어 차단합니다. 익명 집계만 쓰세요." % (os.path.basename(p), pat["id"]))


# ───────────────────────── 감사·진입점 ─────────────────────────
def audit(ctx, data, decision, rule, reason):
    try:
        base = os.environ.get("CLAUDE_PROJECT_DIR") or (ctx.project if ctx else None) or os.getcwd()
        rel = (ctx.pol["audit"]["relative_path"] if ctx else "runs/guard_audit.jsonl")
        maxc = (ctx.pol["audit"]["max_cmd_chars"] if ctx else 240)
        ti = data.get("tool_input") if isinstance(data, dict) and isinstance(data.get("tool_input"), dict) else {}
        raw = json.dumps(ti, ensure_ascii=False, sort_keys=True)
        tool = data.get("tool_name") if isinstance(data, dict) else None
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "case_id": os.environ.get("RT_CASE_ID", ""),
            "tool_name": tool,
            "decision": decision,
            "rule_id": rule,
            "reason": reason,
            "input_sha256": hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest(),
        }
        if tool == "Bash":
            rec["command"] = str(ti.get("command", ""))[:maxc]
        else:  # Write 내용은 PII 가 있을 수 있어 경로만 기록
            rec["path"] = str(ti.get("file_path") or ti.get("notebook_path") or ti.get("url") or "")[:maxc]
        path = os.path.join(base, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
    except Exception:  # noqa: BLE001  로그 실패는 판정에 영향 없음
        pass


def emit_deny(reason):
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason}}, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    data, ctx = {}, None
    try:
        raw = sys.stdin.read()
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("not an object")
        except Exception:  # noqa: BLE001
            data = {}
            raise Deny("F02_PARSE", "PreToolUse 입력 JSON 을 해석할 수 없어 fail-closed 로 차단합니다.")
        pol = load_policy()
        ctx = Ctx(pol, data)
        tool = data.get("tool_name")
        ti = data.get("tool_input")
        if not isinstance(ti, dict):
            raise Deny("F02_PARSE", "tool_input 이 올바르지 않아 fail-closed 로 차단합니다.")
        if tool == "Bash":
            analyze_bash(ctx, ti.get("command"), data)
        elif tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            analyze_write(ctx, tool, ti)
        elif tool == "WebFetch":
            raise Deny("W05_WEBFETCH", pol["webfetch"]["reason"])
        audit(ctx, data, "ALLOW", "ALLOW", "")
        return 0
    except Deny as d:
        audit(ctx, data, "DENY", d.rule, d.reason)
        emit_deny("[%s] %s" % (d.rule, d.reason))
        return 0
    except BaseException as e:  # noqa: BLE001  fail-closed
        audit(ctx, data, "DENY", "F99_EXCEPTION", type(e).__name__)
        emit_deny("[F99_EXCEPTION] 하네스 내부 오류(%s)로 fail-closed 차단합니다." % type(e).__name__)
        return 0


if __name__ == "__main__":
    sys.exit(main())
