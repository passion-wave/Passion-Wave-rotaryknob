#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
image="${1:?Pass a Home Assistant container image}"
shift
if [[ $# -eq 0 ]]; then
  set -- tests
fi

docker run --rm -e PYTHONPATH=/work -v "${repo_dir}:/work" -w /work \
  --entrypoint sh "${image}" -ec '
    python -m venv --system-site-packages /tmp/ha-test
    /tmp/ha-test/bin/python -m pip install --quiet --disable-pip-version-check \
      pytest==8.4.2 pytest-asyncio==1.1.0
    exec /tmp/ha-test/bin/python -m pytest -q "$@"
  ' sh "$@"
