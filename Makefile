# vsterm — a VS Code sandbox manager/launcher/bootstrapper.
# Manages per-spec instances at ~/.vsterm.<name> (each its own
# --user-data-dir). Run `make` to list targets.

SHELL := /bin/bash
BIN   := bin

.DEFAULT_GOAL := help
.PHONY: help init test tox build list stat stop clean extensions freeze info process-compose code prompt nerd-font release release-watch
VENV  := .venv
PY    := $(VENV)/bin/python
STAMP := $(VENV)/.installed
CODE_STAMP := vendor/code/.vsterm-patched
PROMPT_STAMP := vendor/.vsterm-prompt-installed

# Spec names come from the same source as `make list` (specs/<name>.json files).
SPECS := $(shell $(BIN)/build-specs --names 2>/dev/null)

help: ## list targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
	  | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "spec ops (edit the definition):"
	@echo "  create/<name>     scaffold a new spec, then build"
	@echo "  copy/<s>/<d>      duplicate a spec definition (no capture)"
	@echo "  move/<s>/<d>      rename a spec (alias rename/<s>/<d>)"
	@echo "  thaw/<s>[/<d>]    frozen -> thawed (persist)"
	@echo "  remove/<name>     delete a spec definition (alias rm/<name>)"
	@echo "sandbox ops (manage the instance):"
	@echo "  stop/<name>       stop that spec's instance"
	@echo "  clean/<name>      prune that sandbox's regenerable caches"
	@echo "  destroy/<name>    drop only the SANDBOX (definition kept)"
	@echo "bridge ops (cross spec <-> sandbox):"
	@echo "  launch/<name>     spec -> sandbox: bootstrap + run (plain '<name>' is a shortcut)"
	@echo "  snap/<s>[/<d>]    sandbox -> spec: capture CURRENT live layout -> frozen"
	@echo "  freeze/<s>[/<d>]  sandbox -> spec: thawed -> frozen transition"
	@echo "queries:"
	@echo "  stat/<name>       status (state/layout/sandbox); 'make stat' = all"
	@echo "  info/<name>       diagnostics for that sandbox"
	@echo "  logs/<name>       inspect a sandbox's VS Code logs"
	@echo "  screenshot/<name> capture that spec's window -> scratch/<name>.png"
	@echo "  specs: $(SPECS)"

init: $(STAMP) ## venv, then `vsterm bootstrap` (process-compose, managed VS Code, prompt backends, Nerd Font, shared extensions under ~/.vsterm); drop into an activated subshell if interactive
	@$(PY) -m vsterm.cli bootstrap --prompt
	@if [ -t 0 ]; then \
	  echo ">> venv ready — entering subshell ($(VENV)); type 'exit' to leave"; \
	  VIRTUAL_ENV="$(CURDIR)/$(VENV)" PATH="$(CURDIR)/$(VENV)/bin:$$PATH" exec "$${SHELL:-/bin/bash}" -i; \
	else \
	  echo ">> venv ready (no tty); activate with: source $(VENV)/bin/activate"; \
	fi

# Real file target: only (re)installs when pyproject.toml changes or the venv is missing.
$(STAMP): pyproject.toml
	@test -d $(VENV) || python3 -m venv $(VENV)
	@$(PY) -m pip -q install -U pip
	@$(PY) -m pip -q install -e ".[dev,prompt]"
	@touch $@
	@echo ">> installed vsterm + dev deps into $(VENV)"

process-compose: ## install process-compose (per-project process manager) if missing
	@$(PY) -m vsterm.cli bootstrap process-compose

test: $(STAMP) ## run the smoke-test suite
	@$(PY) -m pytest

tox: $(STAMP) ## run tests via tox (isolated build)
	@$(PY) -m tox

release: $(STAMP) ## VERSION=X.Y.Z: test, bump+commit+tag, push, then watch the release CI
	@test -n "$(VERSION)" || { echo ">> usage: VERSION=X.Y.Z make release" >&2; exit 1; }
	@echo "$(VERSION)" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+([.\-+a-zA-Z0-9]*)$$' \
	  || { echo ">> VERSION must look like X.Y.Z, optionally with a suffix (got: $(VERSION))" >&2; exit 1; }
	@[ -z "$$(git status --porcelain)" ] || { echo ">> working tree not clean — commit or stash first" >&2; exit 1; }
	@[ "$$(git branch --show-current)" = "main" ] || { echo ">> must be on the main branch to release" >&2; exit 1; }
	@command -v gh >/dev/null || { echo ">> gh CLI not installed (https://cli.github.com) — needed to watch the release run" >&2; exit 1; }
	@git fetch --quiet origin main
	@[ "$$(git rev-parse HEAD)" = "$$(git rev-parse origin/main)" ] \
	  || { echo ">> local main is out of sync with origin/main — pull/push first" >&2; exit 1; }
	@if git rev-parse "v$(VERSION)" >/dev/null 2>&1; then echo ">> tag v$(VERSION) already exists locally" >&2; exit 1; fi
	@if git ls-remote --exit-code --tags origin "v$(VERSION)" >/dev/null 2>&1; then echo ">> tag v$(VERSION) already exists on origin" >&2; exit 1; fi
	@$(MAKE) --no-print-directory test
	@$(PY) -m vsterm.release "$(VERSION)"
	@git add vsterm/__init__.py && git commit -q -m "release: v$(VERSION)" && git tag -a "v$(VERSION)" -m "v$(VERSION)"
	@git push --follow-tags --quiet origin main
	@echo ">> pushed v$(VERSION) — watching the release CI (builds the wheel/sdist + publishes the GitHub Release)…"
	@$(MAKE) --no-print-directory release-watch VERSION=$(VERSION)

release-watch: ## VERSION=X.Y.Z: attach to + stream the release CI run for v$(VERSION) to completion
	@test -n "$(VERSION)" || { echo ">> usage: VERSION=X.Y.Z make release-watch" >&2; exit 1; }
	@command -v gh >/dev/null || { echo ">> gh CLI not installed (https://cli.github.com)" >&2; exit 1; }
	@echo ">> waiting for the release run to register (up to 60s)…"
	@RUN_ID=""; \
	for i in $$(seq 1 12); do \
	  RUN_ID=$$(gh run list --workflow=release.yml --branch="v$(VERSION)" --limit=1 \
	    --json databaseId -q '.[0].databaseId' 2>/dev/null); \
	  [ -n "$$RUN_ID" ] && break; \
	  sleep 5; \
	done; \
	[ -n "$$RUN_ID" ] || { echo ">> no release run found for v$(VERSION) after 60s (check: gh run list --workflow=release.yml)" >&2; exit 1; }; \
	echo ">> watching run $$RUN_ID …"; \
	gh run watch "$$RUN_ID" --exit-status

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

freeze: ## snapshot installed extensions (~/.vsterm/extensions) into extensions.txt
	@$(PY) -m vsterm.cli extensions freeze

info: info/base ## diagnostics for the base sandbox
info/%:
	@$(PY) -m vsterm.cli version $*

screenshot/%: ## capture a running spec's window -> scratch/<name>.png (xdotool + import)
	@$(BIN)/screenshot $*
