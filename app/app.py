import logging
from copy import deepcopy
from pathlib import Path
import tempfile

import pandas as pd
from sdk.moveapps_spec import hook_impl
from movingpandas import TrajectoryCollection
from hmmcma import Feature
from randomwalks import StateAnnotationMethod
from randomwalks.bindings.walk_visualization import save_trajectory_collection_timed

from app.config import ConfigDto
from app.kernel_io import load_kernel_bundle, load_terrain_weights
from app.trajectory import prepare_input, restore_observations, use_input_states
from app.walker import InterpolationWalker


class App:
    def __init__(self, moveapps_io):
        self.moveapps_io = moveapps_io

    @hook_impl
    def execute(self, data: TrajectoryCollection, config: dict) -> TrajectoryCollection:
        settings = ConfigDto(config)
        working = prepare_input(data)
        existing_states = use_input_states(working, settings)
        kernel_path = self.moveapps_io.get_auxiliary_file_path("transition_kernels")
        weights_path = self.moveapps_io.get_auxiliary_file_path("terrain_weights")
        bundle = load_kernel_bundle(kernel_path) if kernel_path else None
        weights = load_terrain_weights(weights_path) if weights_path else None
        if bundle is not None:
            if not existing_states:
                raise ValueError("Uploaded kernels require existing input annotations; HMM labels cannot be reused safely.")
            mode = "heading_independent" if settings.is_brownian else "correlated"
            if bundle.manifest["mode"] != mode or bundle.manifest["state_col"] != settings.state_col:
                raise ValueError("Uploaded kernel mode and state column must match walk_model and state_col.")
        if weights is not None and not existing_states:
            raise ValueError("Uploaded terrain weights require existing input annotations.")

        logging.info("Starting interpolation with adaptive kernel movement policy (sample factor %d)",
                     settings.sample_factor)
        visualization = self.moveapps_io.create_artifacts_file("animated_trajectories.html")
        Path(visualization).parent.mkdir(parents=True, exist_ok=True)
        result = data
        with tempfile.TemporaryDirectory() as tmp_dir:
            try:
                with InterpolationWalker(
                    data=working,
                    animal_type=settings.animal_type,
                    resolution=settings.grid_resolution,
                    out_directory=tmp_dir,
                    movement_policy=settings.movement_policy,
                    barriers=settings.barriers,
                    n=settings.sample_factor,
                    terrain_transition_weights=weights,
                ) as walker:
                    if not existing_states:
                        walker.annotate_behavior(
                            method=StateAnnotationMethod.HMM,
                            features=[Feature.TURN_ANGLE, Feature.SPEED],
                            num_states=settings.hmm_states,
                        )
                    if bundle is None:
                        kernels_path = self.moveapps_io.create_artifacts_file("kernels.png")
                        Path(kernels_path).parent.mkdir(parents=True, exist_ok=True)
                        walker.get_kernels(
                            kernel_config=settings.kernel_config,
                            state_col=settings.state_col,
                            plot_dir=kernels_path,
                        )
                    else:
                        logging.info("Using uploaded %s kernels with their exported model intervals",
                                     bundle.manifest["mode"])
                        bundle.apply_to(walker)
                    # Preserve inferred annotations in the backend's attribute merge.
                    observations = walker.animal_proc.traj
                    walker.original_data = deepcopy(observations)
                    # The backend resets this index when merging attributes.
                    # MovingPandas may also retain a timestamp column of that name.
                    for trajectory in walker.original_data.trajectories:
                        trajectory.df = trajectory.df.drop(columns=trajectory.df.index.name, errors="ignore")
                    generated = walker.generate_walks(
                        max_cell_size=settings.cell_resolution,
                        barrier_mode=settings.barrier_mode,
                        unmodelled_state_policy=settings.unmodelled_state_policy,
                        max_state_fill_gap=(
                            pd.Timedelta(seconds=settings.max_state_gap_seconds)
                            if settings.unmodelled_state_policy == "previous" else None
                        ),
                        save_plots=False,
                    )
                    result = restore_observations(data, generated, observations, settings.state_col)
            except Exception:
                logging.exception("Random-walk generation failed; returning input")
            else:
                logging.info("Successful interpolation")

        try:
            # Leaflet requires longitude/latitude even when the workflow uses a metric CRS.
            geographic = deepcopy(result)
            for trajectory in geographic.trajectories:
                trajectory.df = trajectory.df.to_crs("EPSG:4326")
            save_trajectory_collection_timed(geographic, visualization)
        except Exception:
            logging.exception("Could not create animated trajectory artifact")
        return result
