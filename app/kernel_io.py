"""Portable NumPy bundles for randomwalks.StateDependentWalker.

This module needs only NumPy and the standard library, so it can also be used
by a consuming MoveApp without installing the kernel fitting dependencies.
"""

from dataclasses import dataclass
import json

import numpy as np


FORMAT = "moveapps.transition-kernels"
FORMAT_VERSION = 1
MODES = ("correlated", "heading_independent")
KERNEL_METADATA = (
    "rnge", "reso", "dx", "radius_cells", "retained_mass",
    "mass_percentile", "dt_model_s",
)


def json_scalar(value):
    """Keep numeric state labels numeric, including NumPy scalar labels."""
    if isinstance(value, np.generic):
        value = value.item()
    if not isinstance(value, (str, int, float, bool)):
        raise ValueError(f"Unsupported state label {value!r}; use numeric or text labels.")
    if isinstance(value, float) and not np.isfinite(value):
        raise ValueError("State labels must be finite.")
    return value


def probability_matrix(density):
    """Convert a fitted density to the discrete mass used by randomwalks."""
    matrix = np.asarray(density, dtype=np.float64)
    if (matrix.ndim != 2 or matrix.shape[0] != matrix.shape[1]
            or matrix.shape[0] < 3 or matrix.shape[0] % 2 != 1
            or not np.isfinite(matrix).all() or (matrix < 0).any()):
        raise ValueError("Kernel must be an odd square, finite, nonnegative matrix.")
    total = float(matrix.sum())
    if not np.isfinite(total) or total <= 0:
        raise ValueError("Kernel must have positive finite probability mass.")
    # All cells have equal area, so dx**2 cancels during normalization.
    return np.ascontiguousarray(matrix / total)


@dataclass
class KernelBundle:
    kernels: dict
    metadata: dict
    manifest: dict

    def apply_to(self, walker):
        """Install the same fields as StateDependentWalker.get_kernels().

        Call generate_walks()/generate_utilization_distribution() afterwards without a kernels=
        override, so RW uses the exported physical model timestep metadata.
        """
        if walker.animal_proc is None:
            # RW currently has no public preparation-only method. This is the
            # same preprocessing call used by get_kernels(), without refitting.
            walker._process_movebank_data(create_landcover=True)
        walker.state_kernels = {state: matrix.copy() for state, matrix in self.kernels.items()}
        walker.state_kernel_metadata = {state: dict(info) for state, info in self.metadata.items()}
        walker.kernel_state_col = self.manifest["state_col"]
        walker.is_brownian = self.manifest["mode"] == "heading_independent"
        walker.dt_tolerance = self.manifest["config"]["dt_tolerance"]
        walker.rnge = max(info["rnge"] for info in self.metadata.values())
        return walker.state_kernels


def load_kernel_bundle(path):
    """Read a self-contained per-mode NPZ auxiliary file without pickle."""
    kernels, metadata = {}, {}
    with np.load(path, allow_pickle=False) as archive:
        manifest = json.loads(str(archive["manifest"].item()))
        if manifest.get("format") != FORMAT or manifest.get("format_version") != FORMAT_VERSION:
            raise ValueError("Unsupported transition kernel bundle format/version.")
        if manifest.get("mode") not in MODES:
            raise ValueError("Unknown kernel mode in bundle.")
        if not isinstance(manifest.get("state_col"), str) or not manifest["state_col"].strip():
            raise ValueError("Bundle must name its state column.")
        tolerance = float(manifest["config"]["dt_tolerance"])
        if not np.isfinite(tolerance) or tolerance < 0:
            raise ValueError("Bundle sampling tolerance must be finite and nonnegative.")
        for entry in manifest["states"]:
            if entry["status"] == "insufficient_steps":
                continue
            if entry["status"] != "fitted":
                raise ValueError("Unknown kernel fit status in bundle.")
            state = json_scalar(entry["state_value"])
            if state in kernels:
                raise ValueError(f"Duplicate kernel state {state!r}.")
            matrix = np.array(archive[entry["array_key"]], dtype=np.float64, order="C")
            probability_matrix(matrix)  # Validate without silently repairing an export.
            if not np.isclose(matrix.sum(), 1.0, rtol=1e-10, atol=1e-12):
                raise ValueError(f"Kernel for state {state!r} is not normalized.")
            info = {key: entry[key] for key in KERNEL_METADATA}
            for key in ("rnge", "dx", "dt_model_s"):
                if not np.isfinite(float(info[key])) or float(info[key]) <= 0:
                    raise ValueError(f"Kernel {key} must be positive and finite.")
            size = matrix.shape[0]
            if info["reso"] != size or info["radius_cells"] != size // 2:
                raise ValueError("Kernel grid metadata does not match its matrix shape.")
            if not np.isclose(size * info["dx"], 2 * info["rnge"]):
                raise ValueError("Kernel spacing does not match its physical range.")
            for key in ("retained_mass", "mass_percentile"):
                if not 0 < float(info[key]) <= 1:
                    raise ValueError(f"Kernel {key} must be in (0, 1].")
            kernels[state], metadata[state] = matrix, info
    if not kernels:
        raise ValueError("Bundle contains no fitted kernels.")
    return KernelBundle(kernels, metadata, manifest)


def load_terrain_weights(path):
    """Read the state/terrain tensor exported by the RW terrain-weight tools."""
    with np.load(path, allow_pickle=False) as archive:
        states = np.array(archive["state_values"])
        terrains = np.array(archive["terrain_values"])
        weights = np.array(archive["weights"], dtype=np.float64)
    if states.ndim != 1 or terrains.ndim != 1 or not len(states) or not len(terrains):
        raise ValueError("Terrain weights require non-empty state_values and terrain_values vectors.")
    states = [json_scalar(value) for value in states]
    if len(set(states)) != len(states) or len(set(terrains.tolist())) != len(terrains):
        raise ValueError("Terrain weights contain duplicate state or terrain labels.")
    if (not np.issubdtype(terrains.dtype, np.number) or not np.isfinite(terrains).all()
            or not np.equal(terrains, np.floor(terrains)).all()):
        raise ValueError("Terrain labels must be integer land-cover codes.")
    if weights.shape != (len(states), len(terrains), len(terrains)):
        raise ValueError("Terrain weight shape must be (states, source terrains, target terrains).")
    if not np.isfinite(weights).all() or (weights < 0).any():
        raise ValueError("Terrain weights must be finite and nonnegative.")
    return {
        state: {
            (int(source), int(target)): float(weights[s, i, j])
            for i, source in enumerate(terrains)
            for j, target in enumerate(terrains)
        }
        for s, state in enumerate(states)
    }
