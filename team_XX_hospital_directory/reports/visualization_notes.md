# Visualization Notes

All figures are drawn with pandas plotting from the pipeline's own tables (nothing typed by hand). The findings below are computed from the data on every run.

## Figure 1 - Facilities per district
![figure 1](figures/facilities_per_district.png)

439 of 690 facilities (64%) have no district or governorate in any source, so this chart shows only the located minority; the largest group is Cairo (185 facilities).

## Figure 2 - Top 15 specialties
![figure 2](figures/top_specialties.png)

Only 218 of 690 facilities (32%) have a mapped specialty; Dentistry is the most common (35 facilities).

## Figure 3 - Facilities found in one, two or three sources
![figure 3](figures/facilities_by_source_count.png)

638 facilities appear in one source, 45 in two and 7 in all three; single-source facilities are mostly a coverage finding (OSM maps far more clinics than the other sources list).

## Figure 4 - Share of missing values per column, before and after cleaning
![figure 4](figures/missing_values_before_after.png)

After cleaning, 'phone' is the emptiest column (86% missing) and phone is missing in 86% of rows; nothing is filled from nothing. District falls only where a source states the governorate (GeoNames).

## Figure 5 - Main numeric column (longitude) before and after cleaning
![figure 5](figures/longitude_before_after.png)

Before cleaning longitudes span 28.97-34.16 (n=687); after cleaning they span 30.91-31.81 (n=591), because records outside the Greater Cairo box were rejected.

## Figure 6 - Rows matched in the main merge vs rows found in only one source
![figure 6](figures/merge_match_counts.png)

OSM-GeoNames merge: 30 pairs matched, 419 OSM records and 112 GeoNames records had no partner; every confirmed match was one-to-one.
