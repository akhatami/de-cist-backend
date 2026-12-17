import time

from retrpred.src.INP_idf_functions.get_retrofit_data2 import get_initial_r_values
from util import BigCache

import warnings
warnings.filterwarnings("ignore")

# Folder of the baseline predictions. Rename it whenever the model or its inputs change, so old results are not reused.
# 'prediction' held results based on the wrong archetype's insulation and infiltration values (#16).
BASELINE_CACHE = "prediction_v2"

default_cooling = {"cooling_system":"no_cooling", "dx_cop": 4}
default_heating = {"heating_system": "gas_boiler", "boiler_eff": 0.95, "hp_cop": 5}

def create_init_record(building):
    init_rec = {}
    # NOTE: These tables are keyed by the Nieman typology (2-21), not by the grouped archetype of `map_archetype` (1-6).
    for component in ["inf_rate","r_wall_ins","r_floor_ins","r_roof_ins","u_window","shgc"]:
        init_rec[component] = get_initial_r_values(building.n_archetype, component)
        if init_rec[component] is None:
            raise ValueError(f"No initial {component} for Nieman typology {building.n_archetype}")

    init_rec |= default_cooling
    init_rec |= default_heating
    init_rec["sim"] = 0 

    # r_*** == r_***_ins
    init_rec["r_wall"] = init_rec["r_wall_ins"]
    init_rec["r_floor"] = init_rec["r_floor_ins"]
    init_rec["r_roof"] = init_rec["r_roof_ins"]

    # All ageing to 1 
    init_rec["ageing_wall"] = 0.9999
    init_rec["ageing_floor"] = 0.9999
    init_rec["ageing_roof"] = 0.9999

    # All years to 0
    init_rec["year_wall"] = 0
    init_rec["year_floor"] = 0
    init_rec["year_window"] = 0
    init_rec["year_roof"] = 0
    init_rec["year_gas_boiler"] = 0
    init_rec["year_heat_pump"] = 0
    init_rec["year_airco"] = 0

    init_rec["u_glazing_type"] = 2
    return init_rec


if __name__ == '__main__':
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Precache the building models and baseline predictions.")
    parser.add_argument("--redo-errored", action="store_true", help="also retry buildings that failed before")
    args = parser.parse_args()

    print("Loading Geomeppy...")
    from geomeppy import IDF

    from dataloader import load_data
    print("Loading Torch...")
    from retrpred.src.gen_function_make_geometry_idf_sample_initial import (
        make_geometry_idf_sample_distr,
    )
    from retrpred.src.niemann import nieman_data
    from retrpred.src.surr_function_make_input_vector_and_predict import (
        function_make_input_vector_and_predict,
    )
    from util import cache_root, get_idd_path, get_initialized_idf, has_typology, is_network_error
    from tqdm_joblib import tqdm_joblib
    from tqdm import tqdm

    print("Done!")

    gdf = load_data()

    base_prediction_cache = BigCache(cache_root / BASELINE_CACHE)
    broken_buildings_cache = BigCache(cache_root / 'broken')
    pred_existence = set(base_prediction_cache.iterkeys())
    niemann_existence = {x for y in nieman_data['BAG Pand ID'].dropna().apply(lambda x : x[1:-1].split(',')) for x in y}
    pure_building_cache = BigCache(cache_root / 'pure_buildings')

    iddfile  = get_idd_path()
    IDF.setiddname(iddfile)

    def precache(idx, building):

        tries = 0
        print(f"{idx:>16} | ", '[.] Pre-caching')
        if idx in pred_existence:
            print(f"{idx:>16} | ", "[o] Already calculated")
            return
        if idx in broken_buildings_cache and not args.redo_errored:
            print(f"{idx:>16} | ", "[s] Errored before, skipping")
            return
        if f'"{idx:0>16}"' not in niemann_existence:
            print(f"{idx:>16} | ", "[n] Skipping, no niemann data available for", f'"{idx:0>16}"')
            return
        if not has_typology(idx):
            print(f"{idx:>16} | ", "[n] Skipping, no Nieman typology (usually not a home)")
            broken_buildings_cache.pop(idx)  # Older versions stored these as broken.
            return
        while tries < 5:
            try:
                (idf, building, records_init_singleb) = get_initialized_idf(int(idx), 1)
                init_rec = [create_init_record(building)]
                first_rec = function_make_input_vector_and_predict(idf, building, init_rec)[0]
                heating = first_rec["heating_dem_m2"]
                cooling = first_rec["cooling_dem_m2"]
                gas = first_rec["heating_gas_m2"]
                elec = first_rec["heating_elec_m2"] + first_rec["cooling_elec_m2"]
                co2 = first_rec["carbon emissions"]
                under = first_rec["avg_underheat_hours"]
                over = first_rec["avg_overheat_hours"]

                base_prediction_cache.set(idx, {"heat": heating, "cool":cooling, "elec": elec,"gas": gas,"co2": co2, "under":under, "over":over})
                
                # Also set the pure building cache.
                pure_building_cache.set(idx, building)

                broken_buildings_cache.pop(idx)
                print(f"{idx:>16} | ", "[s] SUCCESS")
                break
            except KeyboardInterrupt:
                print("Exiting...")
                sys.exit()
            except Exception as e:
                if is_network_error(e):
                    print(f"{idx:>16} | ", f"[?] Could not reach BAG server ({type(e).__name__, e}), retrying in a bit...")
                    tries += 1
                    time.sleep(3)
                    continue
                print(f"{idx:>16} | ", "[!] Could not process building", type(e).__name__, e)
                broken_buildings_cache.set(idx, f"{type(e).__name__}: {e}");
                break
        else:
            print(f"{idx:>16} | ", "[!] Gave up after 5 tries, run precache.py again later")

    from joblib import Parallel, delayed
    with tqdm_joblib(tqdm(desc="Precaching", total=len(gdf.index))) as progress_bar:
        Parallel(n_jobs=16, prefer="threads")(delayed(precache)(idx, building) for idx, building in gdf.iterrows())
