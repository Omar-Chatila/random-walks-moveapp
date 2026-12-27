import inspect
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import create_autospec, patch

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from geopandas.testing import assert_geodataframe_equal
from movingpandas import TrajectoryCollection
from shapely.geometry import Point
from hmmcma import Feature
from randomwalks import AdaptiveKernelMovementPolicy, Animal, BarrierMode, StateAnnotationMethod, StateDependentWalker

from app.app import App
from app.config import ConfigDto
from app.trajectory import prepare_input, restore_observations, use_input_states
from app.walker import InterpolationWalker


@pytest.mark.parametrize('model', [1, 2, 3])
def test_policy_is_always_adaptive_even_with_legacy_settings(model):
    config = ConfigDto({'walk_model': model, 'movement_policy': 'FIXED_STEPS', 'num_steps': 3})
    assert isinstance(config.movement_policy, AdaptiveKernelMovementPolicy)


def test_correlated_uses_automatic_range_and_ignores_brownian_time_override():
    config = ConfigDto({'walk_model': 2, 'brownian_time_factor': 0, 'rnge': 7})
    assert config.kernel_config.range_m is None
    assert config.kernel_config.time_factor is None


def test_brownian_uses_native_interval_divisor():
    config = ConfigDto({'walk_model': 1, 'brownian_time_factor': 3})
    assert config.kernel_config.range_m is None
    assert config.kernel_config.model_timestep_s(900) == 300
    assert config.kernel_config.is_brownian
    assert config.kernel_config.mass_percentile == 0.99


@pytest.mark.parametrize('key,value', [
    ('brownian_time_factor', 0), ('brownian_time_factor', 0.5),
    ('brownian_time_factor', float('nan')), ('hmm_states', 2.5),
    ('sample_factor', 0), ('sample_factor', 2.1), ('sample_factor', True),
    ('walk_model', 1.5), ('dt_tolerance', -0.1), ('dt_tolerance', float('inf')),
    ('max_state_gap_seconds', 0), ('kernel_mass_percentile', 1),
    ('state_source', 'unknown'), ('state_col', ''), ('unmodelled_state_policy', 'future'),
])
def test_invalid_parameters_are_rejected(key, value):
    with pytest.raises(ValueError):
        ConfigDto({'walk_model': 1, key: value})


def test_zero_tolerance_and_model_presets():
    assert ConfigDto({'dt_tolerance': 0}).kernel_config.dt_tolerance == 0
    assert ConfigDto({'animal_type': 1, 'walk_model': 3}).is_brownian
    assert not ConfigDto({'animal_type': 0, 'walk_model': 3}).is_brownian
    assert not ConfigDto({'animal_type': 2, 'walk_model': 3}).is_brownian


def test_barrier_names_match_library_and_animal_presets():
    assert ConfigDto({'animal_type': 1, 'barrier_mode': 'FULL_REACHABILITY'}).barrier_mode == BarrierMode.ALLOW
    assert ConfigDto({'animal_type': 0}).animal_type == Animal.AIRBORNE
    assert ConfigDto({'animal_type': 0}).barrier_mode == BarrierMode.ALLOW
    assert ConfigDto({'animal_type': 2}).barriers is None
    assert ConfigDto({'animal_type': 2}).barrier_mode is None
    config = ConfigDto({'animal_type': 1, 'water_barrier': True, 'builtup_barrier': True})
    assert len(config.barriers) == 2


@pytest.mark.parametrize('model', [1, 2])
@pytest.mark.parametrize('state_source', ['input', 'hmm'])
def test_app_calls_current_walker_interface_in_order(io, tracks, model, state_source):
    walker = create_autospec(InterpolationWalker, instance=True)
    walker.__enter__.return_value = walker
    walker.animal_proc = SimpleNamespace(traj=deepcopy(tracks))
    walker.generate_walks.return_value = deepcopy(tracks)
    with patch('app.app.InterpolationWalker', autospec=True) as constructor, \
         patch('app.app.save_trajectory_collection_timed') as save:
        constructor.return_value = walker
        result = App(io).execute(tracks, {
            'walk_model': model, 'state_source': state_source, 'sample_factor': 3,
            'unmodelled_state_policy': 'previous', 'max_state_gap_seconds': 600,
        })
    assert len(result.trajectories) == 1
    assert isinstance(constructor.call_args.kwargs['movement_policy'], AdaptiveKernelMovementPolicy)
    assert constructor.call_args.kwargs['n'] == 3
    assert constructor.call_args.kwargs['data'] is not tracks
    if state_source == 'hmm':
        walker.annotate_behavior.assert_called_once_with(
            method=StateAnnotationMethod.HMM, features=[Feature.TURN_ANGLE, Feature.SPEED], num_states=3)
    else:
        walker.annotate_behavior.assert_not_called()
    kwargs = walker.get_kernels.call_args.kwargs
    assert kwargs['state_col'] == 'state'
    assert kwargs['kernel_config'].is_brownian == (model == 1)
    walker.generate_walks.assert_called_once_with(
        max_cell_size=50, barrier_mode=BarrierMode.AVOID, unmodelled_state_policy='previous',
        max_state_fill_gap=pd.Timedelta(seconds=600), save_plots=False,
    )
    names = [call[0] for call in walker.mock_calls]
    assert names.index('get_kernels') < names.index('generate_walks')
    assert save.call_count == 1


def test_auto_state_source_and_missing_column(tracks):
    assert use_input_states(tracks, ConfigDto({}))
    for trajectory in tracks.trajectories:
        trajectory.df = trajectory.df.drop(columns='state')
    assert not use_input_states(tracks, ConfigDto({}))
    with pytest.raises(ValueError, match='annotation column'):
        use_input_states(tracks, ConfigDto({'state_source': 'input'}))


def test_custom_state_column(tracks):
    tracks.trajectories[0].df = tracks.trajectories[0].df.rename(columns={'state': 'terrain'})
    assert use_input_states(tracks, ConfigDto({'state_col': 'terrain'}))
    with pytest.raises(ValueError, match='HMM'):
        use_input_states(tracks, ConfigDto({'state_col': 'terrain', 'state_source': 'hmm'}))


@pytest.mark.parametrize('stride', [1, 2, 3, 10])
def test_sampling_keeps_final_anchor_and_full_training_data(tracks, stride):
    walker = object.__new__(InterpolationWalker)
    walker.n = stride
    walker.animal_proc = SimpleNamespace(traj=tracks)
    steps = walker._StateDependentWalker__get_steps()['a']
    expected = sorted(set(range(0, 5, stride)) | {4})
    assert steps.index.equals(tracks.trajectories[0].df.index[expected])
    assert len(tracks.trajectories[0].df) == 5
    assert walker.interpolation_point_counts['a']['interpolation'] == len(expected)


def test_preserves_original_fixes_skipped_animals_and_crs(tracks):
    original = deepcopy(tracks)
    original.trajectories[0].df = original.trajectories[0].df.to_crs('EPSG:3857')
    before = original.trajectories[0].df.copy()
    working = prepare_input(original)
    assert working.get_crs().to_epsg() == 4326
    # Include shifted raster anchors and one new timestamp, omit other observations.
    frame = working.trajectories[0].df.iloc[[0, 2, 4]].copy()
    frame.index = pd.DatetimeIndex([frame.index[0], frame.index[0] + pd.Timedelta(minutes=5), frame.index[-1]], name='timestamp')
    frame.geometry = [Point(3.1, 4.1), Point(3.5, 4), Point(5.1, 4.1)]
    generated = TrajectoryCollection(frame, traj_id_col='animal')
    result = restore_observations(original, generated)
    output = result.trajectories[0].df
    assert len(output) == 6
    assert output.crs == before.crs
    expected = before.copy()
    expected.index.freq = None  # An interpolated index has no fixed frequency.
    assert_geodataframe_equal(output.loc[before.index, before.columns], expected)
    assert_geodataframe_equal(original.trajectories[0].df, before)
    empty = TrajectoryCollection([])
    assert_geodataframe_equal(restore_observations(original, empty).trajectories[0].df, before)


def test_backend_failure_returns_unmodified_input(io, tracks):
    before = tracks.trajectories[0].df.copy()
    with patch('app.app.InterpolationWalker', side_effect=RuntimeError('backend failure')), \
         patch('app.app.save_trajectory_collection_timed'):
        assert App(io).execute(tracks, {}) is tracks
    assert_geodataframe_equal(tracks.trajectories[0].df, before)


def test_artifact_failure_preserves_successful_interpolation(io, tracks):
    walker = create_autospec(InterpolationWalker, instance=True)
    walker.__enter__.return_value = walker
    walker.animal_proc = SimpleNamespace(traj=tracks)
    walker.generate_walks.return_value = tracks
    with patch('app.app.InterpolationWalker', return_value=walker), \
         patch('app.app.save_trajectory_collection_timed', side_effect=RuntimeError('map failure')):
        output = App(io).execute(tracks, {})
    assert output is not tracks
    assert_geodataframe_equal(output.trajectories[0].df, tracks.trajectories[0].df)


def test_appspec_defaults_and_example_config_match():
    root = Path(__file__).resolve().parents[2]
    settings = json.loads((root / 'appspec.json').read_text())['settings']
    defaults = {setting['id']: setting['defaultValue'] for setting in settings if 'defaultValue' in setting}
    example = json.loads((root / 'app-configuration.json').read_text())
    assert defaults == example
    parsed = ConfigDto({})
    assert parsed.dt_tolerance == example['dt_tolerance']
    assert parsed.sample_factor == example['sample_factor']
    assert parsed.cell_resolution == example['cell_resolution']
    for setting in settings:
        if 'options' in setting:
            assert setting['defaultValue'] in [option['value'] for option in setting['options']]
    assert 'kernel_config' in inspect.signature(StateDependentWalker.get_kernels).parameters


def test_insufficient_state_does_not_discard_usable_fitted_kernels(tracks, tmp_path):
    from kernelcma.types import Kernel2D
    usable = Kernel2D(
        np.ones((3, 3)), rnge=1.5, reso=3, dx=1, state_value=0,
        radius_cells=1, retained_mass=0.99, mass_percentile=0.99, dt_model_s=300,
    )
    missing = Kernel2D(None, rnge=None, reso=None, dx=None, state_value=1)
    generate = lambda **kwargs: ((usable, missing), (usable, missing))
    walker = object.__new__(InterpolationWalker)
    walker.animal_proc = SimpleNamespace(
        traj=tracks, annotation_result=None, generate_state_kernels=generate,
    )
    walker.out_directory = str(tmp_path)
    kernels = walker.get_kernels(kernel_config=ConfigDto({}).kernel_config, plot_dir=False)
    assert set(kernels) == {0}
    assert walker.state_kernel_metadata[0]['dt_model_s'] == 300
    assert walker.animal_proc.generate_state_kernels is generate


def test_interpolated_utm_coordinates_follow_new_locations(tracks):
    frame = tracks.trajectories[0].df
    projected = frame.to_crs('EPSG:32631')
    frame['utm_x'] = projected.geometry.x
    frame['utm_y'] = projected.geometry.y
    frame['utm_crs'] = 'EPSG:32631'
    generated_frame = frame.iloc[:2].copy()
    generated_frame.index = pd.DatetimeIndex(
        [frame.index[0], frame.index[0] + pd.Timedelta(minutes=5)], name='timestamp')
    generated_frame.geometry = [Point(3, 4), Point(3.5, 4)]
    generated_frame['backend_grid_x'] = 999
    generated = TrajectoryCollection(generated_frame, traj_id_col='animal')
    output = restore_observations(tracks, generated).trajectories[0].df
    added = output.loc[generated_frame.index[-1]]
    expected = generated_frame.to_crs('EPSG:32631').geometry.iloc[-1]
    np.testing.assert_allclose([added.utm_x, added.utm_y], [expected.x, expected.y])
    assert list(output.columns) == list(frame.columns)
