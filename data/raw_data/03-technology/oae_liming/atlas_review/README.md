# Atlas timing extraction and provenance

This is the reproducible source for the three Atlantic regional curves used
in the optional liming timing case. The curve is a modelling proxy, not a
deployment-weighted estimate for all European waters.

1. Download the three NetCDF files listed in
   [`atlas_provenance.json`](atlas_provenance.json), using the filenames in
   that manifest. Verify the SHA-256 hashes before running the extraction.
   The manifest also pins the publisher's polygon-index notebook.
2. With NumPy, xarray, netCDF4, cftime and matplotlib available, run from
   the repository root, using temporary inputs and outputs:

   ```sh
   python data/raw_data/03-technology/oae_liming/atlas_review/analyse_atlas.py \
     /path/to/atlas-netcdfs /path/to/review-outputs
   python data/raw_data/03-technology/oae_liming/atlas_review/derive_liming_uptake_weights.py \
     /path/to/review-outputs/atlas_candidate_groups.csv /path/to/rederived.csv
   ```

3. Compare `atlas_candidate_groups.csv` with the checked-in
   [`cworthy_atlas_region_shares.csv`](cworthy_atlas_region_shares.csv),
   and `rederived.csv` with
   [`cworthy_liming_timing.csv`](../cworthy_liming_timing.csv).

The extraction differences the first 180 monthly cumulative values and
assigns the signed increments to calendar years. Each seasonal release is
normalized to its own month-180 value before averaging the four seasons.
The three group curves average these Atlantic polygons: North Sea shelf
(016, 062), Northern and western Atlantic (099, 049, 044, 025), and Biscay
and Atlantic Iberia (098, 011, 034). The final derivation weights the three
groups equally. The January polygon-000 experiment distinguishes its actual
Labrador Sea release cells from unlabelled zero-valued mask cells elsewhere.

The input Atlas is attributed to [C]Worthy and
[Zhou et al. (2025)](https://doi.org/10.1038/s41558-024-02179-9), distributed
under [ODC-By 1.0](LICENSE-atlas.txt).
