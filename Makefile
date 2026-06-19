# codeman — a VS Code sandbox manager/launcher/bootstrapper.
# Manages per-variant instances at ~/.vscode-terminal-<variant> (each its own
# --user-data-dir). Run `make` to list targets.

SHELL := /bin/bash
BIN   := bin

.DEFAULT_GOAL := help
.PHONY: help init test tox build list stat stop clean extensions freeze info process-compose
VENV  := .venv
PY    := $(VENV)/bin/python
STAMP := $(VENV)/.installed

# Variant names come from the same source as `make list` (variants/variants.json).
VARIANTS := $(shell $(BIN)/build-variants --names 2>/dev/null)

help: ## list targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
	  | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'
	@echo "  create/<v>     scaffold a new variant <v> in variants.json, then build"
	@echo "  copy/<s>/<d>   duplicate variant DEFINITION (stored layout; no capture/stop)"
	@echo "  move/<s>/<d>   rename variant <s> to <d> (alias: rename/<s>/<d>)"
	@echo "  snap/<s>[/<d>]    capture <s>'s CURRENT live layout -> frozen (in place or to <d>)"
	@echo "  freeze/<s>[/<d>]  thawed -> frozen transition (errors if already frozen)"
	@echo "  thaw/<s>[/<d>]    frozen -> thawed (persist; in place or to <d>)"
	@echo "  launch/<v>     bootstrap + launch a variant in ~/.vscode-terminal-<v>"
	@echo "  stop/<v>       stop just that variant's instance"
	@echo "  clean/<v>      prune that sandbox's regenerable caches"
	@echo "  remove/<v>     delete the variant DEFINITION (entry+workspace+sandbox); alias rm/<v>"
	@echo "  destroy/<v>    remove only the SANDBOX (definition kept; rebuilt on next launch)"
	@echo "  stat/<v>       status summary for that variant (state/layout/sandbox)"
	@echo "  info/<v>       diagnostics for that sandbox"
	@echo "  logs/<v>       inspect a sandbox's VS Code logs"
	@echo "  <variant>      shortcut for launch/<variant>"
	@echo "  variants: $(VARIANTS)"

init: $(STAMP) process-compose ## ensure venv + process-compose (idempotent); drop into an activated subshell if interactive
	@if [ -t 0 ]; then \
	  echo ">> venv ready — entering subshell ($(VENV)); type 'exit' to leave"; \
	  VIRTUAL_ENV="$(CURDIR)/$(VENV)" PATH="$(CURDIR)/$(VENV)/bin:$$PATH" exec "$${SHELL:-/bin/bash}" -i; \
	else \
	  echo ">> venv ready (no tty); activate with: source $(VENV)/bin/activate"; \
	fi

# Real file target: only (re)installs when pyproject.toml changes or the venv is missing.
$(STAMP): pyproject.toml
	@test -d $(VENV) || python3 -m venv $(VENV)
	@$(VENV)/bin/pip -q install -U pip
	@$(VENV)/bin/pip -q install -e ".[dev]"
	@touch $@
	@echo ">> installed codeman + dev deps into $(VENV)"

process-compose: ## install process-compose (per-project process manager) if missing
	@$(BIN)/install-process-compose

test: $(STAMP) ## run the smoke-test suite
	@$(VENV)/bin/pytest

tox: $(STAMP) ## run tests via tox (isolated build)
	@$(VENV)/bin/tox

logs/%: ## inspect a sandbox's VS Code logs: make logs/<variant>
	@python3 -m codeman.logs $*

build: ## (re)generate workspaces/*.code-workspace from variants/variants.json
	@$(BIN)/build-variants

create/%: ## scaffold a new variant <name> in variants.json, then build (CWD=… TERMS=… optional)
	@PYBIN="$(PY)"; [ -x "$$PYBIN" ] || PYBIN=python3; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/create-variant "$*" $(if $(CWD),--cwd "$(CWD)") $(if $(TERMS),--terms "$(TERMS)") \
	  && $(BIN)/build-variants -q

# variant ops: split %  (src or src/dest) on '/' and dispatch to bin/variant-op, then build.
PYBIN = PYBIN="$(PY)"; [ -x "$$PYBIN" ] || PYBIN=python3
copy/%: ## duplicate a variant: copy/<src>/<dest>
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/variant-op copy "$$s" $${d:+"$$d"} && $(BIN)/build-variants -q

move/%: ## rename a variant (entry + sandbox + workspace): move/<src>/<dest>
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/variant-op move "$$s" $${d:+"$$d"} && $(BIN)/build-variants -q

rename/%: ## alias for move/<src>/<dest>
	@$(MAKE) --no-print-directory move/$*

remove/%: ## delete a variant DEFINITION (entry + workspace + sandbox); inverse of create
	@$(PYBIN); PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/variant-op remove "$*" && $(BIN)/build-variants -q

rm/%: ## alias for remove/<v>
	@$(MAKE) --no-print-directory remove/$*

freeze/%: ## thawed -> frozen: freeze/<src>[/<dest>]  (in place if no dest; FORCE=1 if running)
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/variant-op freeze "$$s" $${d:+"$$d"} $(if $(FORCE),--force) && $(BIN)/build-variants -q

thaw/%: ## frozen -> thawed: thaw/<src>[/<dest>]  (in place if no dest)
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/variant-op thaw "$$s" $${d:+"$$d"} && $(BIN)/build-variants -q

snap/%: ## capture a variant's CURRENT live layout -> frozen recipe: snap/<src>[/<dest>] (FORCE=1 = no stop)
	@$(PYBIN); IFS=/ read -r s d _ <<<"$*"; \
	PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/variant-op snap "$$s" $${d:+"$$d"} $(if $(FORCE),--force) && $(BIN)/build-variants -q

list: $(STAMP) ## list known variants (colored)
	@$(PY) $(BIN)/build-variants --list

stat: ## status summary for ALL variants
	@$(PYBIN); PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/variant-stat --all

stat/%: ## status summary for one variant: stat/<v>
	@$(PYBIN); PYTHONPATH="$(CURDIR)" "$$PYBIN" $(BIN)/variant-stat "$*"

# parametric: bootstrap + launch any variant by name (regenerate quietly first)
launch/%:
	@$(BIN)/build-variants -q && $(BIN)/launch $*

# Generate a convenience alias per variant (`make <variant>` -> `launch/<variant>`),
# driven by VARIANTS so new entries in variants.json need no Makefile edits.
.PHONY: $(VARIANTS)
$(foreach v,$(VARIANTS),$(eval $(v): launch/$(v)))

stop: ## stop ALL managed instances
	@$(BIN)/stop

stop/%:
	@$(BIN)/stop $*

clean: ## prune caches from all sandboxes (warns about orphans with no matching variant)
	@names=" $(VARIANTS) "; \
	say() { if [ -x "$(PY)" ]; then PYTHONPATH="$(CURDIR)" "$(PY)" -m codeman.console "$$1" "$$2"; else printf '%s\n' "$$2"; fi; }; \
	for d in "$$HOME"/.vscode-terminal-*; do \
	  [ -d "$$d" ] || continue; \
	  n="$${d##*/.vscode-terminal-}"; \
	  case "$$names" in \
	    *" $$n "*) ;; \
	    *) say warn "clean: orphan sandbox '$$d' — no variant '$$n' (remove with: make destroy/$$n)" ;; \
	  esac; \
	  $(BIN)/clean "$$d"; \
	done

clean/%:
	@$(BIN)/clean $$HOME/.vscode-terminal-$*

destroy/%:
	@$(BIN)/stop --hard $* ; rm -rf $$HOME/.vscode-terminal-$* && echo "destroyed ~/.vscode-terminal-$*"

reseed/%:
	@rm -f $$HOME/.vscode-terminal-$*/.codeman-seeded && echo "reseed: $* rebuilds its layout from the recipe on next launch"

extensions: ## install extensions.txt into the shared extensions dir
	@$(BIN)/install-extensions

freeze: ## snapshot installed extensions into extensions.txt
	@$(BIN)/freeze-extensions

info: info/base ## diagnostics for the base sandbox
info/%:
	@$(BIN)/version-info $*
