# List the recipes.
default:
    @just --list

# Build the package and check what is in it.
build:
    rm -rf dist
    uv build
    uv run --locked python tests/check_wheel.py dist

# Run every check but the tests, fixing what can be fixed.
check:
    uv run --locked pre-commit run --all-files

# Install the dependencies and the git hooks.
setup:
    uv sync --locked
    uv run --locked pre-commit install

# Run the tests in parallel. Arguments go to pytest: just test -k icons
test *arguments:
    uv run --locked pytest --numprocesses=auto {{ arguments }}

# Run everything CI runs.
all: check test build
