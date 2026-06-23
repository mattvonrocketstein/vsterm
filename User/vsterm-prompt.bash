# vsterm managed-prompt rcfile — sourced by a spec's terminals when the spec sets `prompt`.
#
# A per-spec bash profile runs `bash --rcfile <this file> -i` (see vsterm/layout.py
# prompt_profile). `--rcfile` REPLACES ~/.bashrc, so we source it back first, then initialize
# the prompt backend selected per-spec via the terminal env (see vsterm/layout.py prompt_env):
#   VSTERM_PROMPT_BACKEND  starship | oh-my-posh
#   VSTERM_PROMPT_CONFIG   absolute path to the materialized config (omitted -> backend default)
#   VSTERM_ROOT            the vsterm repo root (locates the vendored binary)
#
# The binary is resolved at runtime: vendored copy first (vendor/<backend>/...), then PATH.
# If neither is found the init is skipped and you keep your normal prompt — graceful fallback,
# no errors. Edit this file and relaunch the spec to pick up changes.

# restore the user's interactive shell (aliases, functions, completions, env, PATH tweaks)
[ -f "$HOME/.bashrc" ] && . "$HOME/.bashrc"

# Hand prompt ownership to the managed backend. A prompt framework in ~/.bashrc (liquidprompt,
# powerlevel, a hand-rolled PROMPT_COMMAND/PS1, …) would otherwise keep re-asserting its own
# prompt and the managed one would never show. Reset to a clean slate so starship/oh-my-posh own
# PS1 outright; the aliases/functions/env sourced above are kept.
unset PROMPT_COMMAND
PS1='\$ '

_vsterm_root="${VSTERM_ROOT:-}"

case "${VSTERM_PROMPT_BACKEND:-}" in
  starship)
    _vsterm_bin="$_vsterm_root/vendor/starship/starship"
    command -v "$_vsterm_bin" >/dev/null 2>&1 || _vsterm_bin="$(command -v starship 2>/dev/null || true)"
    if [ -n "$_vsterm_bin" ]; then
      [ -n "${VSTERM_PROMPT_CONFIG:-}" ] && export STARSHIP_CONFIG="$VSTERM_PROMPT_CONFIG"
      eval "$("$_vsterm_bin" init bash)"
    fi
    ;;
  oh-my-posh)
    _vsterm_bin="$_vsterm_root/vendor/oh-my-posh/oh-my-posh"
    command -v "$_vsterm_bin" >/dev/null 2>&1 || _vsterm_bin="$(command -v oh-my-posh 2>/dev/null || true)"
    if [ -n "$_vsterm_bin" ]; then
      if [ -n "${VSTERM_PROMPT_CONFIG:-}" ]; then
        eval "$("$_vsterm_bin" init bash --config "$VSTERM_PROMPT_CONFIG")"
      else
        eval "$("$_vsterm_bin" init bash)"
      fi
    fi
    ;;
esac

unset _vsterm_root _vsterm_bin
