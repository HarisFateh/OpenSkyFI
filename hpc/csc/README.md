# Running the OpenSkyFI Vertiport Atlas on CSC (Roihu + Allas)

Status of CSC services (checked 9 Dec 2026): **Roihu** is CSC's national supercomputer and has been open
since June 2026. It replaces Puhti and Mahti: Puhti compute ended 31 July 2026 and its storage closes
15 Oct 2026. **Allas** is the S3/Swift object storage for research data. **LUMI** remains the option for
very large GPU training. The docs are at https://docs.csc.fi.

## What runs where

| Stage | Resource | Why |
|---|---|---|
| Downloads (`roihu_fetch.sbatch`) | Roihu CPU `small`, array over 9 cities | network-bound; FMI 3-year hourly history takes hours |
| Raw + standard layers | **Allas** buckets `<project>-openskyfi-raw`, `-std` | ~30–60 GB for 9 cities (travel-time matrix alone ~22.5 GB, DSM tiles, GTFS, END noise) |
| DSM → roof flatness (`roihu_roofs.sbatch`) | Roihu CPU `small` (48 GB RAM) | raster processing per city |
| Model runs (`roihu_run_array.sbatch`) | Roihu CPU `small`, 36 tasks = 9 cities × 4 profiles | independent, embarrassingly parallel |
| Roof-equipment segmentation (M3) | Roihu GPU `gpumedium` (GH200, ARM) or LUMI-G | deep learning on orthophotos |
| Results | Allas `<project>-openskyfi-runs` → export → Hugging Face / Zenodo / clients | |

Roihu partitions used here: `test` (15 min), `small` (≤ 72 h, 1 node), `gputest`, `gpumedium`.
CPU nodes are x86 (`roihu-cpu.csc.fi`) and GPU nodes are ARM Grace-Hopper (`roihu-gpu.csc.fi`). Submit
each job from the matching login node and build a separate environment for each architecture.

## Step by step

```bash
# 0. once: project with Roihu + Allas access in MyCSC, then on roihu-cpu.csc.fi
export PROJECT=project_XXXXXXX
cd /projappl/$PROJECT && git clone https://github.com/HarisFateh/OpenSkyFI.git
bash OpenSkyFI/hpc/csc/setup_env.sh          # Tykky container env
printf 'export MML_API_KEY=...\nexport FINGRID_API_KEY=...\nexport DIGITRAFFIC_USER=openskyfi/<you>\n' > ~/.openskyfi.env
chmod 600 ~/.openskyfi.env

# 1. replace project_XXXXXXX in the *.sbatch files, then
cd OpenSkyFI/hpc/csc && mkdir -p logs
sbatch roihu_fetch.sbatch                 # downloads + normalise per city
./allas_sync.sh push-raw                  # keep raw data safe in Allas (scratch is purged)

# 2. sources that need a URL or a manual step (see docs/data_sources.md):
#    Syke END noise zip, AIS obstacle CSV, FINAP GTFS feeds, Helsinki CityGML -> GPKG, DSM mosaics
# 3. roofs and model runs
sbatch roihu_roofs.sbatch
sbatch roihu_run_array.sbatch
./allas_sync.sh push-runs

# 4. package (public = CC BY 4.0 / ODbL-only sources)
openskyfi export /scratch/$PROJECT/openskyfi/runs /scratch/$PROJECT/openskyfi/pkg --channel public
```

## Billing estimate (order of magnitude)

The model step for one city × profile uses 1 core for minutes (synthetic 6 × 6 km city: ~1.5 min). The
Monte Carlo part scales with `n_draws`. A full 36-task array should cost well under 1,000 CPU core-hours.
The FMI download is the slowest step in wall-clock time, not in billing units.

## Data security

Raw licensed data (MML laser 5 p, Statistics Finland paid grid) has redistribution class `internal`. Keep
it in a separate Allas bucket that is not shared publicly. The export step refuses to package any layer
whose lineage contains these sources for the `public` or `commercial` channels.
