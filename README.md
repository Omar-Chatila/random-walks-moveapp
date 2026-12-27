# Random Walks MoveApp

This MoveApp provides a ready-to-use application of the
**state-dependent random walk model** for animal movement simulation
as described in the reference paper below.

---

## Example Outputs

Tiger Shark around Hawaii   |  Wild Boar in Austria
:-------------------------:|:-------------------------:
<img width="1191" height="682" src="https://github.com/user-attachments/assets/e0817c58-500f-4b40-bc9c-4a1d1c140843" /> | <img width="756" height="617" src="https://github.com/user-attachments/assets/bc4370fa-c5a1-48da-822a-47d1c7d604d9" />

---

## Scientific Background

This app is based on the following publication:

> **Discretized Random Walk Models for Efficient Movement Interpolation**  
> *ACM SIGSPATIAL 2024*  
> https://dl.acm.org/doi/10.1145/3678717.3691231

---

## Base Implementation (Algorithm Package)

The core algorithm and model implementation is provided by the
**Random Walks Python package**, which implements the methods described
in the paper:

🔗 **Random Walks – Core Python Implementation (Backend in C)**  
https://github.com/ls11ae/random-walks-python/tree/dev

This MoveApp acts as a **wrapper and integration layer** for MoveApps,
handling input/output, configuration, and execution within the
MoveApps ecosystem.

---

## MoveApp Repository

The MoveApps-specific implementation (this repository):

🔗 https://github.com/Omar-Chatila/random-walks-moveapp

---

## Description

This App interpolates animal trajectories with state-dependent random walks using the
`dev` API of the Random Walks package. It follows the interpolation workflow and
common settings in Section 7.5, Table 7.7 of Omar Chatila's MSc thesis.

Input and output are `MovingPandas.TrajectoryCollection` objects. Every original
observation remains in the output at its exact location and timestamp, including
observations belonging to skipped bridges or animals without a generated walk.
Interpolated points are added in chronological order. The input collection is not
modified, and the output uses its original CRS. Existing UTM coordinate columns
are updated for new points using their `utm_crs`. Projected inputs are converted to
longitude/latitude on a private working copy for the backend and Leaflet map.

By default, the App reuses the `state` column from an earlier segmentation or
terrain-annotation App. If no trajectory has that column, it fits an HMM using
turning angle and speed. A partially annotated collection is rejected; it is not
silently relabelled. Select **Input annotations** to require existing labels or
**HMM** to explicitly fit new behavioral states. The internal HMM writes `state`.
Missing, negative and states without a usable kernel are treated as unmodelled.
Numeric state labels are model labels; they do not have fixed behavioral meanings.

Without an uploaded kernel bundle, kernels are fitted to all observations before
selecting interpolation anchors. Generation always uses `AdaptiveKernelMovementPolicy`:
physical kernel support determines spatial step radius, and kernel model duration
determines timing. Correlated kernels retain their native observation interval.

## Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `animal_type` | `1` | `0`: airborne; `1`: terrestrial; `2`: marine. |
| `water_barrier` | `false` | Treat water as a terrestrial barrier. |
| `builtup_barrier` | `false` | Treat the Built-up land-cover class as a terrestrial barrier. |
| `barrier_mode` | `AVOID` | Terrestrial: penalize crossings (`AVOID`), prohibit crossings (`FORBID`), or ignore barriers (`FULL_REACHABILITY`, mapped to library `ALLOW`). |
| `cell_resolution` | `50` | Maximum grid cell size in metres; passed as `max_cell_size`. |
| `grid_resolution` | `500` | Maximum grid dimensions along the longer axis; passed as `resolution`. Controls spatial windowing together with cell size. |
| `state_source` | `auto` | `auto`: reuse annotations, HMM if absent; `input`: require annotations; `hmm`: fit new states. |
| `state_col` | `state` | Existing state or terrain annotation column. Internal HMM uses `state`. |
| `hmm_states` | `3` | Internal HMM state count (2–4); ignored when using input annotations. |
| `sample_factor` | `1` | Positive integer `n`: retain every n-th fix as an anchor, always including the final fix. Kernel fitting uses all fixes. |
| `unmodelled_state_policy` | `skip` | Skip affected bridges, or use `previous` to reuse the most recent modeled state within the allowed time gap. |
| `max_state_gap_seconds` | `3600` | Positive maximum age of the previous modeled state at the bridge endpoint. Used only for `previous`; no future-state filling. |
| `dt_tolerance` | `0.1` | Relative tolerance around the dominant observation interval for kernel fitting. `0.1` accepts ±10%; `0` requires exact intervals. Correlated fits test both consecutive intervals. |
| `walk_model` | `1` | `1`: heading-independent (Brownian); `2`: correlated; `3`: animal preset (Brownian for terrestrial, correlated otherwise). |
| `brownian_time_factor` | `1` | Factor ≥1 dividing the native interval for heading-independent kernels. `2` halves it. Ignored for correlated or uploaded kernels. |
| `kernel_mass_percentile` | `0.99` | Retained probability, strictly between 0 and 1, for automatically determining kernel support. Ignored for uploaded kernels. |
| `transition_kernels` | optional file | One portable NPZ kernel bundle from the Transition Kernels MoveApp. |
| `terrain_weights` | optional file | One NPZ tensor of state-specific terrain-transition weights. |

Airborne movement ignores barriers. Marine movement uses the backend preset:
water is traversable and land is a hard barrier, independently of the terrestrial
barrier settings. Strict barriers can prevent interpolation, including when a
rasterized endpoint falls on a forbidden cell. Original fixes are still retained.

Existing IDs `cell_resolution` and `grid_resolution` are retained for saved workflows.
Legacy `walk_model=3` and `FULL_REACHABILITY` remain supported. Old movement-policy,
explicit step-count, reference-speed and manual kernel-range settings are ignored.
`dt_tolerance` is a relative deviation, not a multiple of the median sampling interval;
review saved values such as `2` or `3` (±200% or ±300%).

## Precomputed kernels and terrain weights

Upload `kernels_correlated.npz` or `kernels_heading_independent.npz` from the
Transition Kernels MoveApp as **Precomputed Transition Kernels**. The bundle
contains normalized discrete probability matrices and a versioned JSON manifest
(`moveapps.transition-kernels`, version 1) with state labels, physical range,
grid spacing, retained mass and `dt_model_s` per state. Individual raw density
`.npy` files and per-state metadata files are not self-contained bundles.

The selected `walk_model` and `state_col` must match the bundle. Labels must have
the same meaning as in the training data. Uploaded kernels bypass kernel fitting
and keep their exported physical timing and support; the App does not apply the
local time factor or refit an HMM. Existing input annotations are required.
MoveApps cannot pass these artifacts automatically between Apps: download the
bundle from the kernel App and upload it here.

The optional terrain-weight NPZ uses the format exported by the Random Walks
terrain-weight tools (`terrain_pair_weights.npz`):

```python
np.savez_compressed(
    "terrain_pair_weights.npz",
    weights=weights,              # shape: (number of states, terrains, terrains)
    state_values=state_values,    # state labels in tensor order
    terrain_values=terrain_values,  # integer land-cover codes in tensor order
)
```

The last two tensor axes mean source and target terrain respectively. Weights
must be finite and nonnegative; `1` is neutral and `0` prohibits a transition.
State labels must match existing input annotations. Both file formats are read
with `allow_pickle=False`.

## Artifacts

- `kernels.png`: kernel overview when kernels are fitted inside this App.
- `animated_trajectories.html`: animated Leaflet map of the output trajectories.

## Requirements and failure handling

Each trajectory requires a defined CRS, valid point geometry and a valid timestamp
index. Regular observation intervals and enough displacements per modeled state
are necessary for reliable kernel fitting. Correlated kernels additionally require
consecutive displacements. Few observations, irregular sampling, large spatial
jumps and long time gaps can cause poor estimates or skipped bridges. The backend
currently limits a bridge to 1000 time steps.

Invalid settings, missing required annotation columns, incompatible bundles and
invalid auxiliary files raise errors before generation. Backend failures are logged
and return the unchanged input. Failure to create the map does not discard a
successful interpolation. A skipped bridge adds no synthetic points; its original
observations remain in the output.

## Development and hosted installation

`environment.yml` targets the upstream `dev` branch. See
[developer_README.md](developer_README.md#local-sdk-installation) for installation
from sibling checkouts and running the tests.

The inspected `dev` revision (`86c5d62`) imports `GeographicWalk.py` and
`LocationError.py` from its package initializer, but those two files are only
present as untracked files in the local base checkout. They must be published
upstream before a fresh Git-based MoveApps build can import the package. Local
validation uses the complete sibling working tree, including these files.
