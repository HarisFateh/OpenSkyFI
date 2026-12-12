# Website and dataset release
GitHub Pages: repository Settings → Pages → Build and deployment → Source: GitHub Actions. Then run Publish research website from Actions. The static research workspace has no server, accounts or operational APIs. It is not a commercial transaction service. Use a separate approved host for a future paid product.

Hugging Face: create a dataset repository (suggested name OpenSkyFI-Synthetic-Screening), prepare a narrowly scoped write token, store it as GitHub Actions secret HF_TOKEN. Run Publish synthetic benchmark to Hugging Face manually with the actual owner/name. Public release is optional; existing repository visibility is not altered. Real geospatial observations are not uploaded. Verify the dataset card and manifest after publication.

The reference site could not be retrieved; this is a new static implementation based on the project's requirements, not a byte-for-byte export.

Real-data release: the City of Helsinki's building footprint layer is CC BY 4.0. Use a distinct Hugging Face dataset repository (suggested OpenSkyFI-Helsinki-Footprints) and repository-scoped HF_HELSINKI_TOKEN. Run Build real Helsinki footprint dataset with the target repo_id. Leave the input empty to build a downloadable artifact only. The workflow retains attribution, source hashes and retrieval metadata; no per-building locations or operational labels are exported.
