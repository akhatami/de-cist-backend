"""The flags given to the surrogate models must be the ones they were trained with; the training data is the reference."""
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SRC = Path(__file__).resolve().parent.parent / "retrpred" / "src"


@pytest.fixture(scope="module")
def training_sample():
    with zipfile.ZipFile(SRC / "training" / "building_database_training_final.zip") as z:
        with z.open("building_database_training_final.csv") as f:
            data = pd.concat(chunk.iloc[::200] for chunk in pd.read_csv(f, chunksize=20000))
    assert set(data["n_archetype"]) >= {2, 3, 6, 7, 8, 21}
    return data


@pytest.fixture(scope="module")
def our_flags(training_sample):
    from retrpred.src.OUT_functions.output_predict2 import make_one_hot_features

    rows = [make_one_hot_features(*r) for r in
            training_sample[["n_archetype", "heat_system_type", "cool_system_type"]].itertuples(index=False)]
    return pd.concat(rows).set_index(training_sample.index)


def test_flags_equal_those_in_the_training_data(training_sample, our_flags):
    expected = training_sample[our_flags.columns].astype(int)
    pd.testing.assert_frame_equal(our_flags.astype(int), expected)


@pytest.mark.parametrize("meta", sorted((SRC / "OUT_models").glob("*/*_meta.json")), ids=lambda p: p.parent.name)
def test_every_flag_a_model_needs_is_provided(meta, our_flags):
    needed = json.loads(meta.read_text(encoding="utf-8")).get("one_hot_columns", [])
    assert set(needed) <= set(our_flags.columns)


def test_heating_prediction_is_close_to_the_simulated_value_for_apartments(training_sample, our_flags):
    from retrpred.src.OUT_functions.output_predict2 import load_models, predict_heating

    model, input_scaler, output_scaler = load_models()[:3]
    data = training_sample.assign(**our_flags)
    data = data[data["n_archetype"].isin([2, 3, 4, 5]) & (data["heat_system_type"] != "no_heating")]
    predicted = [predict_heating(data.iloc[[i]], model, input_scaler, output_scaler) for i in range(len(data))]
    assert np.abs(predicted - data["heating_dem_m2"]).mean() < 3  # kWh/m2; was 24 with the apartment flag missing.


def test_unknown_flag_is_an_error():
    from retrpred.src.OUT_functions.output_predict2 import make_one_hot_features

    with pytest.raises(ValueError):
        make_one_hot_features(0, "gas_boiler", "no_cooling")
    with pytest.raises(ValueError):
        make_one_hot_features(7, "stove", "no_cooling")
