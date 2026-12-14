import math
import pytest
from openskyfi.hexgrid import CITY_CENTRES,study_cells,cells_geojson,normalized_shannon_contribution_entropy

def test_h3_study_area():
    cells=study_cells("Helsinki",resolution=9,ring=5)
    assert len(cells)==91
    geo=cells_geojson("Helsinki",cells)
    assert len(geo["features"])==91
    p=geo["features"][0]
    assert p["geometry"]["coordinates"][0][0]==p["geometry"]["coordinates"][0][-1]
    assert p["properties"]["coverage"]==0 and not p["properties"]["operational_approval"]

def test_more_cells_with_more_rings():
    assert len(study_cells("Tampere",ring=9))==271
    assert len(CITY_CENTRES)>=10

def test_entropies():
    assert normalized_shannon_contribution_entropy({"a":1,"b":1},{"a":1,"b":1})==pytest.approx(1)
    assert normalized_shannon_contribution_entropy({"a":1,"b":0},{"a":1,"b":1})==pytest.approx(0)
    assert normalized_shannon_contribution_entropy({"a":None,"b":None},{"a":1,"b":1}) is None
    assert normalized_shannon_contribution_entropy({"a":1},{"a":1,"b":1})==pytest.approx(0)
    with pytest.raises(ValueError):normalized_shannon_contribution_entropy({"a":1.5},{"a":1})

def test_cell_budget():
    with pytest.raises(ValueError):study_cells("Helsinki",resolution=9,ring=12,max_cells=100)
    with pytest.raises(ValueError):study_cells("Helsinki",resolution=16,ring=2)
    with pytest.raises(ValueError):study_cells("nonsense")
