# vsterm — a VS Code sandbox manager/launcher/bootstrapper.
# Manages per-spec instances at ~/.vsterm.<name> (each its own
# --user-data-dir). Run `make` to list targets.

SHELL := /bin/bash
BIN   := bin

.PHONY: init test tox build list stat stop clean extensions freeze info process-compose code prompt nerd-font release
VENV  := .venv
PY    := $(VENV)/bin/python
STAMP := $(VENV)/.installed
CMK   := $(VENV)/bin/compose.mk
CODE_STAMP := vendor/code/.vsterm-patched
PROMPT_STAMP := vendor/.vsterm-prompt-installed

# Spec names come from the same source as `make list` (specs/<name>.json files).
SPECS := $(shell $(BIN)/build-specs --names 2>/dev/null)

# compose.mk (pip-installed via the `dev` extra -> .venv/bin/compose.mk) provides the standard
# builtins -- notably `help` (auto target listing) and `.DEFAULT_GOAL := __main__` -- plus the
# canonical `gitops.release` flow.  It lives in the venv, so it's present only after `make init`;
# `-include` keeps parsing clean before then (run `make init` first).
# CMK_PLUGINS_DIR points at the plugins the pip shim bundles alongside it (where gitops.cmk
# lives); JIT-staging lands there too (under .venv, gitignored).
export CMK_PLUGINS_DIR := $(abspath $(VENV))/share/compose.mk/cmk
-include $(CMK)
ifneq ($(wildcard $(CMK)),)
$(call include.plugins, gitops.cmk)
# compose.mk's default goal is `__main__`; map bare `make` to its standard target listing.
__main__: help
# Watch vsterm's release CI (re-checks the tag, gates on tests, builds + publishes the Release).
gitops.watch := release.yml
# The one project-specific release step: bump the single source of truth + commit, so the tag
# gitops.release creates points at the version-bump commit.  Auto-discovered + run (before the
# tag) by gitops.release because it matches `gitops.release.*`.  version=/VERSION= both work.
gitops.release.version:
	@$(PY) -m vsterm.release "$${VERSION}" \
	  && git add vsterm/__init__.py \
	  && git commit -q -m "release: v$${VERSION}"
endif

init: $(STAMP) ## venv, then `vsterm bootstrap` (process-compose, managed VS Code, prompt backends, Nerd Font, shared extensions under ~/.vsterm); drop into an activated subshell if interactive
	@$(PY) -m vsterm.cli bootstrap --prompt
	@if [ -t 0 ]; then \
	  echo ">> venv ready — entering subshell ($(VENV)); type 'exit' to leave"; \
	  VIRTUAL_ENV="$(CURDIR)/$(VENV)" PATH="$(CURDIR)/$(VENV)/bin:$$PATH" exec "$${SHELL:-/bin/bash}" -i; \
	else \
	  echo ">> venv ready (no tty); activate with: source $(VENV)/bin/activate"; \
	fi

# Real file target: only (re)installs when pyproject.toml changes or the venv is missing.
# The `dev` extra brings in compose.mk (its pip shim drops compose.mk + the stdlib plugins
# into the venv), which this Makefile includes for its builtins + the `gitops.release` flow.
$(STAMP): pyproject.toml
	@test -d $(VENV) || python3 -m venv $(VENV)
	@$(PY) -m pip -q install -U pip
	@$(PY) -m pip -q install -e ".[dev,prompt]"
	@touch $@
	@echo ">> installed vsterm + dev deps (incl. compose.mk) into $(VENV)"

process-compose: ## install process-compose (per-project process manager) if missing
	@$(PY) -m vsterm.cli bootstrap process-compose

test: $(STAMP) ## run the smoke-test suite
	@$(PY) -m pytest

tox: $(STAMP) ## run tests via tox (isolated build)
	@$(PY) -m tox

# Release is delegated to compose.mk's canonical `gitops.release` (included above once it's
# pip-installed).  This entry gates on a version + the local test suite, then hands off
# (preflight -> bump+commit -> tag+push -> watch CI).  The recursive `$(MAKE)` re-parses after
# $(STAMP) has installed compose.mk, so the freshly-`-include`d gitops.release is in scope.
release: $(STAMP) ## version=X.Y.Z: test, then compose.mk gitops.release (bump + tag + push + watch CI)
	@test -n "$(VERSION)$(version)" || { echo ">> usage: version=X.Y.Z make release" >&2; exit 1; }
	@$(MAKE) --no-print-directory test
	@$(MAKE) --no-print-directory gitops.release

logs/%: ## inspect a sandbox's VS Code logs: make logs/<name>
	@python3 -m vsterm.logs $*

build: ## (re)generate workspaces/*.code-workspace from specs/*.json
	@$(BIN)/build-specs

create/%: ## scaffold a new spec <name> as specs/<name>.json, then build (CWD=… TERMS=… optional)
	@PYBIN="$(PY)"; [ -x "$$PYBIN" ] || PYBIN=python3; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/create-spec "$*" $(if $(CWD),--cwd "$(CWD)") $(if $(TERMS),--terms "$(TERMS)") \
	  && $(BIN)/build-specs -q

# spec ops: split %  (src or src/dest) on '/' and dispatch to bin/spec-op, then build.
PYBIN = PYBIN="$(PY)"; [ -x "$$PYBIN" ] || PYBIN=python3
copy/%: ## duplicate a spec: copy/<src>/<dest>
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/spec-op copy "$$s" $${d:+"$$d"} && $(BIN)/build-specs -q

move/%: ## rename a spec (entry + sandbox + workspace): move/<src>/<dest>
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/spec-op move "$$s" $${d:+"$$d"} && $(BIN)/build-specs -q

rename/%: ## alias for move/<src>/<dest>
	@$(MAKE) --no-print-directory move/$*

remove/%: ## delete a spec DEFINITION (entry + workspace + sandbox); inverse of create
	@$(PYBIN); PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/spec-op remove "$*" && $(BIN)/build-specs -q

rm/%: ## alias for remove/<name>
	@$(MAKE) --no-print-directory remove/$*

freeze/%: ## thawed -> frozen: freeze/<src>[/<dest>]  (in place if no dest; FORCE=1 if running)
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/spec-op freeze "$$s" $${d:+"$$d"} $(if $(FORCE),--force) && $(BIN)/build-specs -q

thaw/%: ## frozen -> thawed: thaw/<src>[/<dest>]  (in place if no dest)
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/spec-op thaw "$$s" $${d:+"$$d"} && $(BIN)/build-specs -q

snap/%: ## capture a spec's CURRENT live layout -> frozen recipe: snap/<src>[/<dest>] (FORCE=1 = no stop)
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/spec-op snap "$$s" $${d:+"$$d"} $(if $(FORCE),--force) && $(BIN)/build-specs -q

list: $(STAMP) ## list known specs (colored)
	@$(PY) $(BIN)/build-specs --list

stat: ## status summary for ALL specs
	@$(PYBIN); PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/spec-stat --all

stat/%: ## status summary for one spec: stat/<name>
	@$(PYBIN); PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/spec-stat "$*"

# parametric: bootstrap + launch any spec by name (regenerate quietly first)
launch/%:
	@$(BIN)/build-specs -q && $(BIN)/launch $*

# Generate a convenience alias per spec (`make <name>` -> `launch/<name>`),
# driven by SPECS so new spec files need no Makefile edits.
.PHONY: $(SPECS)
$(foreach v,$(SPECS),$(eval $(v): launch/$(v)))
$(foreach v,$(SPECS),$(eval $(v).stat: stat/$(v)))
$(foreach v,$(SPECS),$(eval $(v).snap: snap/$(v)))
$(foreach v,$(SPECS),$(eval $(v).thaw: thaw/$(v)))
$(foreach v,$(SPECS),$(eval $(v).freeze: freeze/$(v)))
stop: ## stop ALL managed instances
	@$(BIN)/stop

stop/%:
	@$(BIN)/stop $*

# sandbox ops delegate to the CLI, which resolves the sandbox path (new ~/.vsterm/sandboxes/<name>
# with legacy fallback) in one place — see vsterm.paths.sandbox / vsterm.cli.
clean: ## prune caches from all sandboxes (warns about orphans with no matching spec)
	@$(PY) -m vsterm.cli clean

clean/%:
	@$(PY) -m vsterm.cli clean $*

destroy/%:
	@$(PY) -m vsterm.cli destroy $*

reseed/%:
	@$(PY) -m vsterm.cli reseed $*

code: $(CODE_STAMP) ## download the vsterm-managed VS Code (private copy; one for ALL specs). CSS is patched in per-launch.

# Real file target for the DOWNLOAD only (heavy, ~130MB) — a no-op once vendor/code exists.
# The CSS patch is NOT gated here: bin/launch re-applies it on every launch, so editing
# User/vsterm.css needs only a relaunch. (`setup` here also patches once for immediate use.)
$(CODE_STAMP): $(BIN)/managed-code
	@$(BIN)/managed-code setup
	@touch $@

prompt: $(PROMPT_STAMP) ## download the managed shell-prompt backends (starship + oh-my-posh)

# Eager install of both backends. NOT a dep of `init` (kept lean): bin/launch fetches the one a
# spec needs on demand. Re-run with `rm $(PROMPT_STAMP)` or `FORCE=1 bin/managed-prompt setup`.
$(PROMPT_STAMP): $(BIN)/managed-prompt
	@$(BIN)/managed-prompt setup
	@touch $@

nerd-font: ## install a Nerd Font (~/.local/share/fonts) so prompt glyphs render (idempotent)
	@$(PY) -m vsterm.cli bootstrap font

extensions: ## install extensions.txt into the shared extensions dir (~/.vsterm/extensions)
	@$(PY) -m vsterm.cli extensions install

freeze: ## snapshot installed extensions into the SHIPPED repo manifest (maintainer; commit the result)
	@$(PY) -m vsterm.cli extensions freeze --repo

info: info/base ## diagnostics for the base sandbox
info/%:
	@$(PY) -m vsterm.cli version $*

screenshot/%: ## capture a running spec's window -> ~/.vsterm/scratch/<name>.png (xdotool + import)
	@$(BIN)/screenshot $*
