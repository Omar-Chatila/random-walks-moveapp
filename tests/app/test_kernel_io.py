import json
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest
from randomwalks.core.MixedWalker import MixedWalker

from app.app import App
from app.kernel_io import load_kernel_bundle, load_terrain_weights


@pytest.fixture
def bundle_path(tmp_path):
    matrix = np.arange(1, 10, dtype=float).reshape(3, 3)
    matrix /= matrix.sum()
    manifest = {
        'format': 'moveapps.transition-kernels', 'format_version': 1,
        'mode': 'heading_independent', 'state_col': 'state', 'config': {'dt_tolerance': 0.1},
        'states': [{
            'state_value': 0, 'status': 'fitted', 'array_key': 'state_000',
            'rnge': 1.5, 'reso': 3, 'dx': 1, 'radius_cells': 1,
            'retained_mass': 0.99, 'mass_percentile': 0.99, 'dt_model_s': 300,
        }],
    }
    path = tmp_path / 'kernels_heading_independent.npz'
    np.savez_compressed(path, manifest=json.dumps(manifest), state_000=matrix)
    return path


def test_kernel_bundle_retains_axes_labels_and_physical_timing(bundle_path):
    bundle = load_kernel_bundle(bundle_path)
    matrix = np.arange(1, 10, dtype=float).reshape(3, 3)
    np.testing.assert_array_equal(bundle.kernels[0], matrix / matrix.sum())
    walker = SimpleNamespace(animal_proc=object())
    bundle.apply_to(walker)
    assert walker.is_brownian
    assert walker.state_kernel_metadata[0]['dt_model_s'] == 300
    assert walker.rnge == 1.5


@pytest.mark.parametrize('field,value', [('dt_model_s', 0), ('rnge', -1), ('reso', 9)])
def test_kernel_bundle_rejects_bad_physical_metadata(bundle_path, field, value):
    with np.load(bundle_path, allow_pickle=False) as archive:
        manifest = json.loads(str(archive['manifest'].item()))
        matrix = archive['state_000']
    manifest['states'][0][field] = value
    np.savez_compressed(bundle_path, manifest=json.dumps(manifest), state_000=matrix)
    with pytest.raises(ValueError):
        load_kernel_bundle(bundle_path)


def test_terrain_weights_keep_state_and_pair_axes(tmp_path):
    path = tmp_path / 'terrain_pair_weights.npz'
    values = np.array([[[1, 0.5], [2, 1]], [[0, 3], [4, 5]]], dtype=float)
    np.savez_compressed(path, weights=values, state_values=['rest', 'walk'], terrain_values=[10, 80])
    weights = load_terrain_weights(path)
    assert weights['rest'][(10, 80)] == 0.5
    assert weights['walk'][(80, 10)] == 4
    assert weights['walk'][(10, 10)] == 0
    values[0, 0, 0] = np.nan
    np.savez_compressed(path, weights=values, state_values=['rest', 'walk'], terrain_values=[10, 80])
    with pytest.raises(ValueError, match='finite'):
        load_terrain_weights(path)


def test_uploaded_model_mismatch_fails_before_backend(io, tracks, bundle_path):
    with patch.object(io, 'get_auxiliary_file_path', side_effect=[str(bundle_path), None]), \
         patch('app.app.InterpolationWalker') as constructor:
        with pytest.raises(ValueError, match='mode and state column'):
            App(io).execute(tracks, {'walk_model': 2})
    constructor.assert_not_called()


@pytest.mark.parametrize('model', [1, 2])
def test_uploaded_kernels_drive_native_interpolation(io, tracks, bundle_path, tmp_path, monkeypatch, model):
    """Use the real C walker and metadata; replace only external terrain/projection I/O."""
    import importlib
    state = importlib.import_module('randomwalks.core.StateDependentWalker')
    from randomwalks import TerrainMapHandle
    from randomwalks.bindings.mixed_walk import MixedWalkBinding

    if model == 2:
        with np.load(bundle_path, allow_pickle=False) as archive:
            manifest = json.loads(str(archive['manifest'].item()))
            matrix = archive['state_000']
        manifest['mode'] = 'correlated'
        np.savez_compressed(bundle_path, manifest=json.dumps(manifest), state_000=matrix)
    tracks.trajectories[0].df['state'] = 0
    identity = SimpleNamespace(transform=lambda x, y: (x, y))
    monkeypatch.setattr(state, 'segments_for_steps', lambda steps, **kwargs: [(0, len(steps) - 1)])
    monkeypatch.setattr(state, 'padded_utm_bbox', lambda *args, **kwargs: ((0, 0, 8, 8), 32, 'N', 32632, identity, identity))
    monkeypatch.setattr(state, '_padded_projected_point_bounds', lambda *args, **kwargs: (0, 0, 8, 8))
    monkeypatch.setattr(state, 'grid_shape_from_bbox', lambda *args: (9, 9))
    monkeypatch.setattr(state, 'utm_to_grid', lambda nx, ny, bounds, x, y: (round(x), round(y)))
    monkeypatch.setattr(TerrainMapHandle, 'landcover_to_discrete', lambda **kwargs: TerrainMapHandle.single_value(1, 9, 9))

    def prepare(self, create_landcover=True):
        self.animal_proc = SimpleNamespace(
            traj=self.data, terrain_TIFFs={'a': 'unused.tif'}, terrain_paths={'a': 'unused.txt'},
        )
    monkeypatch.setattr(MixedWalker, '_process_movebank_data', prepare)
    calls = []
    native_walk = MixedWalkBinding.walk
    def counted(*args, **kwargs):
        calls.append(True)
        return native_walk(*args, **kwargs)
    monkeypatch.setattr(MixedWalkBinding, 'walk', counted)
    before = tracks.trajectories[0].df.copy()
    with patch.object(io, 'get_auxiliary_file_path', side_effect=[str(bundle_path), None]), \
         patch('app.walker.StateDependentWalker.get_kernels', side_effect=AssertionError('must not refit')):
        result = App(io).execute(tracks, {'walk_model': model, 'sample_factor': 3})
    assert len(calls) == 2  # 0 -> 3 and 3 -> 4, including the final observation.
    output = result.trajectories[0].df
    assert len(output) > len(before)
    assert output.index.is_unique
    assert output.index[0] == before.index[0]
    assert output.index[-1] == before.index[-1]
    for timestamp in before.index:
        assert output.loc[timestamp].geometry == before.loc[timestamp].geometry
    assert (tmp_path / 'animated_trajectories.html').is_file()
    assert not (tmp_path / 'kernels.png').exists()
