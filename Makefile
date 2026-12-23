.PHONY: install install-client lint format format-check ty test test-integration test-integration-local check build smoke

install:
	uv sync

# Install `datamasque-python` from a branch of its repository, as CI does:
# the branch with the name of the current branch, else `main`.
# A later `uv sync` or `uv run` puts the locked version back;
# pass `--no-sync` to `uv run`, or set `UV_NO_SYNC=1`, to keep this one.
# Usage: make install-client
#        make install-client CLIENT_BASE_REF=epic/DM-1234-a-b-c  (tried after the current branch)
install-client:
	@requirement="$$(./scripts/client_requirement.sh)" && uv pip install "$$requirement"

lint:
	uv run ruff check src/ scripts/ tests/
	uv run deptry src/

format:
	uv run ruff format src/ scripts/ tests/
	uv run ruff check --fix --select I src/ scripts/ tests/

ty:
	uv run ty check src/

test:
	uv run pytest

test-integration:
	uv run pytest -m integration

# Run integration tests against the DataMasque instance in your active
# `~/.config/datamasque-cli/config.toml` profile. Saves typing DM_TEST_* env
# vars when smoke-testing a branch against your own dev instance.
test-integration-local:
	@eval "$$(python3 scripts/active_profile_env.py)" && uv run pytest -m integration

check: lint format-check ty test smoke

format-check:
	uv run ruff format --check src/ scripts/ tests/

build:
	uv build

# Build the wheel and install it into a clean venv, as a user's machine would,
# with `datamasque-python` from its branch (see `install-client`).
smoke:
	rm -rf dist
	uv build
	./scripts/installation_smoke_test.sh --client-branch
