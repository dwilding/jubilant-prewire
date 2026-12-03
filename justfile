set ignore-comments

[private]
default:
  @just --summary --unsorted

format:
  uv run ruff check --fix
  uv run ruff format

lint:
  uv run ruff check
  uv run ruff format --diff
  uv run ty check

unit: (test "tests/unit")

plugin: (test "tests/plugin")

functional: (test "tests/functional")

[private]
test args:
  uv run pytest -vv {{args}}
