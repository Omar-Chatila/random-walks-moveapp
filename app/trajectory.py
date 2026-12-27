"""Prepare private geographic data and preserve exact observations in output."""

from copy import deepcopy

import pandas as pd
from movingpandas import TrajectoryCollection


def prepare_input(data):
    if not isinstance(data, TrajectoryCollection) or not data.trajectories:
        raise ValueError("Input must be a non-empty MovingPandas TrajectoryCollection.")
    working = deepcopy(data)
    # MovingPandas permits t=None when its dataframe already has a time index;
    # the current backend requires a named timestamp column during coercion.
    working.t = data.t or working.trajectories[0].df.index.name or "timestamp"
    for trajectory in working.trajectories:
        if trajectory.df.crs is None:
            raise ValueError(f"Trajectory {trajectory.id!r} has no CRS.")
        if not isinstance(trajectory.df.index, pd.DatetimeIndex) or trajectory.df.index.hasnans:
            raise ValueError("Trajectory timestamps must be a valid DatetimeIndex.")
        if (trajectory.df.geometry.isna().any() or trajectory.df.geometry.is_empty.any()
                or not trajectory.df.geom_type.eq("Point").all()):
            raise ValueError("Trajectory locations must be non-empty points.")
        trajectory.df = trajectory.df.to_crs("EPSG:4326")
        trajectory.df.index.name = working.t
        trajectory.df[working.t] = trajectory.df.index
    return working


def use_input_states(data, settings):
    present = [settings.state_col in trajectory.df for trajectory in data.trajectories]
    if settings.state_source == "hmm":
        if settings.state_col != "state":
            raise ValueError("Internal HMM annotation uses state_col='state'.")
        return False
    if all(present):
        return True
    if settings.state_source == "input" or any(present):
        raise ValueError(f"Every trajectory must contain annotation column {settings.state_col!r}.")
    if settings.state_col != "state":
        raise ValueError(f"No annotation column {settings.state_col!r}; internal HMM uses 'state'.")
    return False


def restore_observations(original, generated, annotated=None, state_col="state"):
    """Keep every original fix, including failed bridges, in the original CRS."""
    result = deepcopy(original)
    generated_by_id = {trajectory.id: trajectory for trajectory in generated.trajectories}
    annotated_by_id = {} if annotated is None else {
        trajectory.id: trajectory for trajectory in annotated.trajectories
    }
    for trajectory in result.trajectories:
        observed = trajectory.df.copy()
        states = annotated_by_id.get(trajectory.id)
        if states is not None and state_col in states.df:
            observed[state_col] = states.df[state_col].reindex(observed.index)
        walk = generated_by_id.get(trajectory.id)
        if walk is None or walk.df.empty:
            trajectory.df = observed
            continue
        interpolated = walk.df.to_crs(observed.crs).copy()
        # Original locations and attributes take precedence over rasterized anchors.
        interpolated = interpolated.loc[~interpolated.index.isin(observed.index)]
        if interpolated.empty:
            trajectory.df = observed
            continue
        # Keep the workflow schema instead of leaking backend grid coordinates.
        interpolated = interpolated.reindex(columns=observed.columns)
        if {"utm_x", "utm_y", "utm_crs"}.issubset(interpolated.columns):
            for utm_crs, indices in interpolated.groupby("utm_crs").groups.items():
                projected = interpolated.loc[indices].to_crs(utm_crs)
                interpolated.loc[indices, "utm_x"] = projected.geometry.x.to_numpy()
                interpolated.loc[indices, "utm_y"] = projected.geometry.y.to_numpy()
        combined = pd.concat([observed, interpolated])
        combined = combined.loc[~combined.index.duplicated(keep="first")].sort_index()
        id_col = original.get_traj_id_col()
        combined[id_col] = combined[id_col].astype(observed[id_col].dtype)
        trajectory.df = combined
    return result
