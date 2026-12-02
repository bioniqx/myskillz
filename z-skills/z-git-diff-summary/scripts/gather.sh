#!/usr/bin/env bash
# z-git-diff-summary / gather.sh — one-shot, parallel, byte-gated context gatherer.
# Portable: bash 3.2 (macOS) + BSD/mawk/gawk. No GNU `timeout` needed. Read-only for the repo.
# Usage: gather.sh [base-branch]     Env: GLM_GDS_REMOTE GLM_GDS_FETCH_TIMEOUT GLM_GDS_FRESH_SECS GLM_GDS_NO_FETCH GLM_GDS_EXCLUDE
set -u
export GIT_PAGER=cat GIT_OPTIONAL_LOCKS=0 GIT_TERMINAL_PROMPT=0 GCM_INTERACTIVE=never LC_ALL=C
export GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh -oBatchMode=yes -oConnectTimeout=4}"
FETCH_TIMEOUT=${GLM_GDS_FETCH_TIMEOUT:-6}   # seconds; fetch never blocks longer than this
FRESH_SECS=${GLM_GDS_FRESH_SECS:-300}       # skip fetch if base ref was updated this recently
OUT_CAP=28500                            # stay under the ~30KB Bash/tool output cap
READ_MAX=${GLM_GDS_READ_MAX:-80000}          # <= this: main agent reads chunks itself (no subagents)
READ_CHUNK=45000                         # per-Read chunk (well under Read token cap)
FAN_CHUNK=${GLM_GDS_FAN_CHUNK:-64000}        # min bytes per subagent chunk (~18k tokens: one Read)
G="git -c core.quotepath=off -c diff.external= -c color.ui=never"

$G rev-parse --is-inside-work-tree >/dev/null 2>&1 || { echo NOT_A_REPO; exit 0; }
cd "$($G rev-parse --show-toplevel)" || exit 0
MAXN=3  # FAST subagent wave. SLOW is 4. Same numbers as handoff.lane_policy.
if [ -f .claude/dev-team/mode ]; then
  read -r _gmode _ < .claude/dev-team/mode || _gmode=fast
  [ "$_gmode" = "slow" ] && MAXN=4
fi
T=$(mktemp -d "${TMPDIR:-/tmp}/z-gds.XXXXXX") || { echo "GATHER_FAILED (mktemp)"; exit 0; }
( find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'z-gds.*' -mmin +180 -exec rm -rf {} + ) >/dev/null 2>&1 &   # GC old runs

EXC=(); PATS=""
for p in package-lock.json npm-shrinkwrap.json yarn.lock pnpm-lock.yaml bun.lockb bun.lock Cargo.lock \
         poetry.lock uv.lock Pipfile.lock Gemfile.lock composer.lock go.sum Podfile.lock pubspec.lock packages.lock.json \
         '*.min.js' '*.min.css' '*.map' '*.snap' '*.pb.go' '*_pb2.py' '*.g.dart' '*.freezed.dart' '*.generated.*' '*.meta' \
         'dist/**' 'build/**' 'out/**' 'vendor/**' 'node_modules/**' ${GLM_GDS_EXCLUDE:-}; do
  EXC+=(":(exclude,glob)**/$p"); PATS="$PATS $p"
done

# ---- remote & base branch -------------------------------------------------------------
REMOTE=${GLM_GDS_REMOTE:-origin}
$G remote | grep -qx "$REMOTE" || REMOTE=$($G remote | head -n1)
has(){ $G rev-parse -q --verify "$1^{commit}" >/dev/null 2>&1; }
ARG=${1:-}; ARG=${ARG#refs/heads/}; [ -n "$REMOTE" ] && ARG=${ARG#"$REMOTE"/}
case "$ARG" in *[!A-Za-z0-9._/-]*|''|-*) ARG_OK=0 ;; *) ARG_OK=1 ;; esac
[ -n "${1:-}" ] && [ $ARG_OK -eq 0 ] && echo "WARN_BASE_ARG_IGNORED=$1"
if [ $ARG_OK -eq 1 ]; then B=$ARG
else
  B=""
  [ -n "$REMOTE" ] && B=$($G symbolic-ref -q --short "refs/remotes/$REMOTE/HEAD" 2>/dev/null) && B=${B#"$REMOTE"/}
  if [ -z "$B" ]; then
    B=$($G for-each-ref --format='%(refname)' \
      ${REMOTE:+"refs/remotes/$REMOTE/main"} ${REMOTE:+"refs/remotes/$REMOTE/master"} \
      ${REMOTE:+"refs/remotes/$REMOTE/develop"} ${REMOTE:+"refs/remotes/$REMOTE/trunk"} \
      refs/heads/main refs/heads/master refs/heads/develop refs/heads/trunk 2>/dev/null | awk '
      { remote = (index($0, "refs/remotes/") == 1)
        base = $0
        if (remote) { sub(/^refs\/remotes\/[^\/]+\//, "", base) }
        else { sub(/^refs\/heads\//, "", base) }
        c = 0
        if (base == "main") c = 1; else if (base == "master") c = 2
        else if (base == "develop") c = 3; else if (base == "trunk") c = 4
        if (!c) next
        pri = c * 10 + (remote ? 0 : 5)
        if (best == "" || pri < best + 0) { best = pri; B = base } }
      END { print B }')
  fi
  B=${B:-main}
fi

# An explicit tag or SHA has no remote branch to fetch: skip the fetch and say so, with no stale-base
# alarm. One ref-name lookup, only for an explicit argument: a branch prints refs/heads/... or
# refs/remotes/..., a tag refs/tags/..., a SHA nothing.
IMM=0
if [ $ARG_OK -eq 1 ]; then
  case "$($G rev-parse --symbolic-full-name "$B" 2>/dev/null)" in refs/heads/*|refs/remotes/*) ;; *) IMM=1 ;; esac
fi

# ---- fetch in background (portable timeout, never prompts, never holds our stdout) ----------
FST=skip
if [ "$IMM" = 0 ] && [ -n "$REMOTE" ] && [ -z "${GLM_GDS_NO_FETCH:-}" ]; then
  last=$($G log -g -n1 --date=unix --format=%gd "refs/remotes/$REMOTE/$B" 2>/dev/null | sed -n 's/.*@{\([0-9]*\)}.*/\1/p')  # reflog time, not commit time
  STAMP=$($G rev-parse --git-path "z-gds-fetched-$(printf %s "$REMOTE-$B" | tr '/' '_')")
  st=$(cat "$STAMP" 2>/dev/null); [ -n "$st" ] && { [ -z "$last" ] || [ "$st" -gt "$last" ]; } && last=$st
  if [ -n "$last" ] && [ $(( $(date +%s) - last )) -lt "$FRESH_SECS" ]; then FST=fresh
  else
    FST=run
    (
      $G fetch --no-tags --quiet --no-write-fetch-head --no-recurse-submodules "$REMOTE" \
        "+refs/heads/$B:refs/remotes/$REMOTE/$B" >/dev/null 2>&1 & fp=$!
      ( sleep "$FETCH_TIMEOUT"; kill "$fp" 2>/dev/null ) >/dev/null 2>&1 & wp=$!
      wait "$fp"; rc=$?; echo $rc > "$T/frc"; kill "$wp" 2>/dev/null; [ $rc -eq 0 ] && date +%s > "$STAMP"
    ) >/dev/null 2>&1 &
    FJOB=$!
  fi
fi

pick_ref(){ if [ -n "$REMOTE" ] && has "$REMOTE/$B"; then echo "$REMOTE/$B"; elif has "refs/heads/$B"; then echo "$B"; elif has "$B"; then echo "$B"; fi; }

# diff generation depends ONLY on the merge-base -> speculate on the cached ref while fetch runs.
gen(){ # $1=merge-base $2=outdir
  mkdir -p "$2"
  $G diff -M --no-ext-diff --ignore-submodules=dirty --numstat "$1" > "$2/numstat" 2>/dev/null &
  $G diff -M --no-ext-diff --ignore-submodules=dirty "$1" -- . "${EXC[@]}" 2>/dev/null | grep -v '^index [0-9a-f]' > "$2/patch" &
  wait; : > "$2/done"
}
untracked(){ # synthetic patch for untracked (not ignored) text files; git diff <mb> misses them
  # ONE ls-files call (NUL-safe) and ONE awk pass classify every path against the same noise globs
  # as EXC: kept paths go to the loop below; noise is collapsed per dir, capped at 50, listed in NUMSTAT.
  : > "$T/u.patch"; : > "$T/u.numstat"; n=0
  $G ls-files -z --others --exclude-standard -- . 2>/dev/null | tr '\0' '\001' | awk -v RS='\001' -v ORS='\001' -v pats="$PATS" -v out="$T/u.numstat" '
    BEGIN { np = split(pats, g, " ")
      for (i = 1; i <= np; i++) { d[i] = (g[i] ~ /\/\*\*$/); x = g[i]; if (d[i]) sub(/\/\*\*$/, "", x)
        gsub(/[.+(){}|^$]/, "\\\\&", x); gsub(/\*\*/, "@@", x); gsub(/\*/, "[^/]*", x); gsub(/\?/, "[^/]", x); gsub(/@@/, ".*", x)
        re[i] = "(^|/)" x (d[i] ? "/" : "$") } }
    { k = ""; bs = 0   # outermost match wins (smallest start; a dir beats a file on a tie)
      for (i = 1; i <= np; i++) if (match($0, re[i]) && (k == "" || RSTART < bs || (RSTART == bs && d[i]))) {
        bs = RSTART; k = d[i] ? substr($0, 1, RSTART + RLENGTH - 1) : $0; if (bs <= 1 && d[i]) break }
      if (k == "") { print; next }
      if (!(k in s)) { s[k] = 1; if (++c <= 50) printf "-\t-\t%s (new, untracked, noise: content skipped)\n", k >> out } }
    END { if (c > 50) printf "... +%d more untracked noise paths\n", c - 50 >> out; close(out) }' | tr '\001' '\0' | LC_ALL=C sort -z > "$T/u.keep.z"
  while IFS= read -r -d '' f; do
    n=$((n+1)); [ $n -gt 400 ] && { echo "... more untracked files omitted" >> "$T/u.numstat"; break; }
    [ -f "$f" ] || continue
    if [ ! -s "$f" ]; then printf '0\t0\t%s (new, untracked, empty)\n' "$f" >> "$T/u.numstat"; continue; fi
    if ! grep -Iq . "$f" 2>/dev/null || [ "$(wc -c < "$f")" -gt 400000 ]; then
      printf -- '-\t-\t%s (new, untracked, binary/large)\n' "$f" >> "$T/u.numstat"; continue; fi
    l=$(awk 'END{print NR}' "$f")
    printf '%s\t0\t%s (new, untracked)\n' "$l" "$f" >> "$T/u.numstat"
    { printf 'diff --git a/%s b/%s\nnew file (untracked)\n--- /dev/null\n+++ b/%s\n@@ -0,0 +1,%s @@\n' "$f" "$f" "$f" "$l"
      sed 's/^/+/' "$f"; } >> "$T/u.patch"
  done < "$T/u.keep.z"
}
untracked & UJOB=$!

REF0=$(pick_ref); MB0=""
if [ -n "$REF0" ]; then MB0=$($G merge-base "$REF0" HEAD 2>/dev/null); [ -n "$MB0" ] && { gen "$MB0" "$T/a" & SPEC=$!; }; fi

BR=$($G branch --show-current 2>/dev/null); TICKET=$(printf '%s' "$BR" | grep -oE '[A-Z][A-Z0-9]+-[0-9]+' | head -n1)

[ "$FST" = run ] && wait "$FJOB"
FRC=$(cat "$T/frc" 2>/dev/null || echo 1)
if [ "$FST" = run ]; then
  # a fetch actually ran: refs may have moved, so re-resolve and recompute the merge-base.
  REF=$(pick_ref)
  [ -z "$REF" ] && { echo "NO_BASE=$B (remote=${REMOTE:-none}). Ask user for the base branch."; exit 0; }
  MB=$($G merge-base "$REF" HEAD 2>/dev/null) || { echo "NO_MERGE_BASE ref=$REF"; exit 0; }
else
  # no fetch ran: nothing could have moved since REF0/MB0 were computed -> reuse them (1 merge-base call total).
  REF=$REF0
  [ -z "$REF" ] && { echo "NO_BASE=$B (remote=${REMOTE:-none}). Ask user for the base branch."; exit 0; }
  MB=$MB0
  [ -z "$MB" ] && { echo "NO_MERGE_BASE ref=$REF"; exit 0; }
fi
if [ "$MB" = "$MB0" ]; then D="$T/a"; wait "${SPEC:-}" 2>/dev/null; else gen "$MB" "$T/b"; D="$T/b"; fi
wait "$UJOB" 2>/dev/null

cat "$D/patch" "$T/u.patch" > "$T/diff.patch"
cat "$D/numstat" "$T/u.numstat" > "$T/numstat"
NF=$(grep -c . "$T/numstat"); BYTES=$(wc -c < "$T/diff.patch" | tr -d ' ')

# ---- header ------------------------------------------------------------------------------
H="$T/head"
{
  echo "BRANCH=${BR:-(detached HEAD)} TICKET=${TICKET:-none} REF=$REF MB=$(printf %.10s "$MB")"
  case "$IMM:$FST:$FRC" in
    1:*) echo "BASE=immutable (tag or sha $B; not fetched)";;
    0:run:0) echo "BASE=fresh (fetched)";; 0:fresh:*) echo "BASE=fresh (fetched <${FRESH_SECS}s ago)";;
    0:skip:*) echo "WARN_STALE_BASE (no remote / fetch disabled): using $REF";;
    *) echo "WARN_STALE_BASE (fetch failed/timeout ${FETCH_TIMEOUT}s): using cached $REF";;
  esac
  [ "$IMM" = 0 ] && [ "$REF" = "$B" ] && [ -n "$REMOTE" ] && echo "WARN_STALE_BASE_LOCAL (no $REMOTE/$B; using local $B)"
  echo "AHEAD_BEHIND(behind ahead)=$($G rev-list --left-right --count "$REF...HEAD" 2>/dev/null | tr '\t' ' ')"
  $G diff --quiet HEAD 2>/dev/null || echo "UNCOMMITTED=yes (included)"
  echo "== STYLE (recent base subjects) =="; $G log -n 6 --no-merges --format='%s' "$REF" 2>/dev/null
  echo "== INTENT (branch commits) =="; $G log -n 40 --no-merges --format='* %s%n%b' "$REF..HEAD" 2>/dev/null | grep -v '^[[:space:]]*$' | head -c 3000; echo
  echo "== NUMSTAT (+ - path; noise files counted, content excluded) files=$NF diff_bytes=$BYTES =="
  head -n 150 "$T/numstat"; [ "$NF" -gt 150 ] && echo "... +$((NF-150)) more in $T/numstat"
} > "$H"
HB=$(wc -c < "$H" | tr -d ' ')

# ---- chunker: whole-file blocks, contiguous by path (related code stays together); giant files split at hunks
chunk(){ # $1=max bytes $2=max lines -> $T/c/NNN.patch (default sizes fit ONE Read call)
  rm -rf "$T/c"; mkdir -p "$T/c"
  awk -v tgt="$1" -v maxl="$2" -v dir="$T/c" '
    function put(txt, L, n, nm){
      if (cn==0 || (cl>0 && (cl+L>tgt || cln+n>maxl))) { if (cn) close(fn); cn++; cl=0; cln=0; fn=sprintf("%s/%03d.patch",dir,cn); nf[cn]=0; first[cn]=nm }
      printf "%s", txt > fn; cl+=L; cln+=n; if (nm!=last[cn]) { nf[cn]++; last[cn]=nm } }
    function emit(   i, pc, pb, pl){ if (hdr=="") return
      if (hb+bb <= tgt && hl+bl <= maxl) { pc=""; for (i=1;i<=nh;i++) pc=pc hk[i]; put(hdr pc, hb+bb, hl+bl, nm) }
      else { pc=""; pb=0; pl=0
        for (i=1;i<=nh;i++){ if (pc!="" && (hb+pb+hkb[i]>tgt || hl+pl+hkl[i]>maxl)) { put(hdr pc, hb+pb, hl+pl, nm); pc=""; pb=0; pl=0 }
          pc=pc hk[i]; pb+=hkb[i]; pl+=hkl[i] }
        if (pc!="" || nh==0) put(hdr pc, hb+pb, hl+pl, nm) }
      hdr=""; nh=0; hb=0; hl=0; bb=0; bl=0 }
    function addhk(line,   L){ L=length(line)+1; hk[nh]=hk[nh] line "\n"; hkb[nh]+=L; hkl[nh]++; bb+=L; bl++ }
    /^diff --git / { emit(); hdr=$0 "\n"; hb=length($0)+1; hl=1; inh=1; nm=$0; sub(/^diff --git a\//,"",nm); sub(/ b\/.*$/,"",nm); next }
    inh && /^@@/ { inh=0 }
    inh { hdr=hdr $0 "\n"; hb+=length($0)+1; hl++; next }
    /^@@/ { nh++; hk[nh]=""; hkb[nh]=0; hkl[nh]=0; addhk($0); next }
    { if (nh==0 || hkl[nh]>=maxl-hl-2 || hkb[nh]>=tgt-hb-200) { nh++; hk[nh]=""; hkb[nh]=0; hkl[nh]=0; if (nh>1) addhk("@@ (hunk continued) @@") }
      addhk($0) }
    END { emit(); if (cn) close(fn); print cn+0 > (dir "/count")
      for (i=1;i<=cn;i++) print i "\t" nf[i] "\t" first[i] (nf[i]>1 ? " .. " last[i] : "") > (dir "/index") }
  ' "$T/diff.patch"
  cat "$T/c/count"
}

cat "$H"
if [ "$NF" -eq 0 ]; then echo "EMPTY_DIFF"
elif [ "$BYTES" -eq 0 ]; then echo "ONLY_NOISE_OR_BINARY (see NUMSTAT; describe from paths)"
elif [ $((HB + BYTES)) -le $OUT_CAP ]; then echo "MODE=INLINE"; echo "== DIFF =="; cat "$T/diff.patch"
elif [ "$BYTES" -le "$READ_MAX" ]; then
  N=$(chunk $READ_CHUNK 1900)
  echo "MODE=READ chunks=$N  -> Read ALL these files in ONE message (parallel Read calls):"
  i=1; while [ $i -le "$N" ]; do printf '%s/c/%03d.patch\n' "$T" $i; i=$((i+1)); done
else
  TL=$(awk 'END{print NR}' "$T/diff.patch")
  tgt=$(( BYTES * 23 / 20 / MAXN + 1 )); [ $tgt -lt $FAN_CHUNK ] && tgt=$FAN_CHUNK
  ml=$(( TL * 23 / 20 / MAXN + 1 )); [ $ml -lt 1900 ] && ml=1900
  N=$(chunk $tgt $ml)
  if [ "$N" -gt "$MAXN" ]; then
    # one pass: group the measured chunk index arithmetically; awk never re-runs on the patch
    per=$(( (N + MAXN - 1) / MAXN ))
    ml=$((ml * per))  # merged chunks can hold up to per x ml lines; keeps the NOTE gate truthful
    awk -F'\t' -v per="$per" -v dir="$T/c" '
      { g = int((FNR - 1) / per) + 1; nf[g] += $2
        n = split($3, rr, / \.\. /)
        if (!(g in gf)) gf[g] = rr[1]
        gl[g] = rr[n]; ng = g }
      END { for (i = 1; i <= ng; i++)
              print i "\t" nf[i] "\t" gf[i] (gf[i] == gl[i] ? "" : " .. " gl[i]) > (dir "/index.new") }' "$T/c/index"
    m=0; i=1
    while [ "$i" -le "$N" ]; do
      m=$((m+1)); j=$((i + per - 1)); [ "$j" -gt "$N" ] && j=$N
      k=$i; : > "$T/c/.m"
      while [ "$k" -le "$j" ]; do cat "$T/c/$(printf '%03d' "$k").patch" >> "$T/c/.m"; k=$((k+1)); done
      mv "$T/c/.m" "$T/c/.new-$(printf '%03d' "$m")"
      i=$((j + 1))
    done
    k=1; while [ "$k" -le "$m" ]; do mv "$T/c/.new-$(printf '%03d' "$k")" "$T/c/$(printf '%03d' "$k").patch"; k=$((k+1)); done
    while [ "$k" -le "$N" ]; do rm -f "$T/c/$(printf '%03d' "$k").patch"; k=$((k+1)); done
    mv "$T/c/index.new" "$T/c/index"; echo "$m" > "$T/c/count"; N=$m
  fi
  # A chunk can fit in 8 lanes and still be larger than one Read.
  if [ "$ml" -gt 1900 ] || [ "$tgt" -gt "$READ_CHUNK" ]; then
    echo "NOTE: chunks exceed one Read (lines<=$ml bytes<=$tgt): subagents must page with offset/limit"
  fi
  echo "MODE=FAN_OUT chunks=$N dir=$T/c  (idx files first..last):"
  while IFS="$(printf '\t')" read -r i n r; do printf '%s/c/%03d.patch  files=%s  %s\n' "$T" "$i" "$n" "$r"; done < "$T/c/index"
  echo "== TOP FILES (lines changed, top 15) =="
  awk -F'\t' '$1 ~ /^[0-9]+$/ && $2 ~ /^[0-9]+$/ { printf "%d\t%s\n", $1 + $2, $3 }' "$T/numstat" | sort -rn | head -n 15
fi
