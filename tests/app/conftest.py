import geopandas as gpd
import pandas as pd
import pytest
from movingpandas import TrajectoryCollection
from shapely.geometry import Point
from sdk.moveapps_io import MoveAppsIo


@pytest.fixture
def tracks():
    times = pd.date_range('2026-01-01', periods=5, freq='10min', name='timestamp')
    frame = gpd.GeoDataFrame(
        {'animal': ['a'] * 5, 'state': [0, 0, 0, -1, 0], 'segment_id': [0] * 5,
         'value': [1, 2, 3, 4, 5]},
        geometry=[Point(x, 4) for x in (3, 4, 5, 6, 5)], index=times, crs='EPSG:4326',
    )
    return TrajectoryCollection(frame, traj_id_col='animal')


@pytest.fixture
def io(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_ARTIFACTS_DIR', str(tmp_path))
    monkeypatch.setenv('USER_APP_FILE_HOME_DIR', str(tmp_path / 'auxiliary'))
    return MoveAppsIo()


