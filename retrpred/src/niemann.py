from pathlib import Path

import pandas as pd

nieman_data = pd.read_csv(Path(__file__).resolve().parent / 'ep_nieman_tudelft_18_10.csv')


def select_representative_units(data: pd.DataFrame) -> pd.DataFrame:
    """One unit (address) per building, indexed by 'BAG Pand ID'.

    A building is modelled after a single unit, and only residential units with a Nieman typology can be modelled.
    So take the first such unit, and only fall back to the first unit of the building when it has none. Otherwise a
    shop on the ground floor hides the homes above it.
    """
    modellable = data['Nieman Typologie'].notna() & data['Gebruiksdoel'].str.contains('woonfunctie', na=False)
    ordered = pd.concat([data[modellable], data[~modellable]])
    return ordered.drop_duplicates('BAG Pand ID').set_index('BAG Pand ID', drop=False)


representative_units = select_representative_units(nieman_data)


def get_representative_unit(bag_pand_id: str) -> pd.Series | None:
    """The Nieman row that represents a building, or None if it has no row of its own."""
    if bag_pand_id not in representative_units.index:
        return None
    return representative_units.loc[bag_pand_id]
