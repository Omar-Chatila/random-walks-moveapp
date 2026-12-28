#!/usr/bin/env bash
# Run with the target Conda environment active. Optional argument: projects root.
set -euo pipefail
projects_root="${1:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)}"
for project in RW-Python-gitlab kernelcma environmentcma hmmcma segmentationcma; do
    test -f "$projects_root/$project/pyproject.toml" || {
        echo "Missing checkout: $projects_root/$project" >&2
        exit 1
    }
done
# Force replacement even when the checkout still reports the same version.
# Keep the local CMA sources: dependency resolution would fetch their Git URLs.
python -m pip install --no-deps --force-reinstall \
    "$projects_root/environmentcma" \
    "$projects_root/hmmcma" \
    "$projects_root/segmentationcma" \
    "$projects_root/kernelcma" \
    "$projects_root/RW-Python-gitlab" \
    '--config-settings=cmake.args=-DENABLE_CUDA=OFF;-DBUILD_TESTING=OFF' \
    --config-settings=build-dir=build/moveapps-cpu
python -m pip check
python - <<'PY'
import inspect
from importlib.metadata import distribution
from randomwalks import AdaptiveKernelMovementPolicy, StateDependentWalker
from kernelcma import KernelConfig
assert 'kernel_config' in inspect.signature(StateDependentWalker.get_kernels).parameters
print('random_walk source:', distribution('random_walk').read_text('direct_url.json'))
print('Adaptive policy and KernelConfig imports OK')
PY
