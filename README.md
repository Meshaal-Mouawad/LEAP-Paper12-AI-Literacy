# Assessing AI Literacy in Managerial Decision-Making: Linking Actions and Reasons to Evidence

LEAP Paper 12 replication code, prepared from manuscript v1.9. Author: Meshaal Obaid Mouawad, Mississippi State University. ORCID: https://orcid.org/0000-0002-1152-8324.

This public code repository preserves the original analysis and verification scripts. The companion Paper 12 research dataset is registered at Harvard Dataverse: https://doi.org/10.7910/DVN/VREIFC. Download and extract that archive when accessible. The original HAIID dataset remains at https://github.com/kailas-v/human-ai-interactions, with its source license preserved. The initial code snapshot is commit 32557596c130f5cf9f78aadc14b8fedf260d70ac.

## Run against the deposited data

`python verify_deposit.py --data-dir /path/to/extracted/Paper12_Research_Data_v1.0`

This verifies the archived files and derives the recorded summaries without editing data or assigning new ratings. For the original computation, run `python restore_upstream.py --data-dir /path/to/extracted/Paper12_Research_Data_v1.0 --out paper12_working`, then follow the data archive's README. Original scripts use paths relative to their preserved evidence tree; execute write-producing scripts only in the reconstructed working copy. Install `requirements.txt` for the secondary analysis, schema checks and plotting. No original raw CSV is included in this code-only archive.

Use a single versioned GitHub release and archive it using GitHub–Zenodo integration when submitting to Data & Policy. Cite both the data and version-specific code DOI after they exist. Preserve upstream MIT attribution; apply the author's chosen licensing terms to original code at publication. Do not substitute the HAIID repository for the Paper 12 code deposit.

<!-- SUBMISSION-STATUS-START -->
## Journal Submission

- Publisher: Cambridge University Press
- Journal: Data & Policy
- Special collection: Literacy at a Time of AI
- Manuscript ID: DAP-2026-0523
- Submitted: 28 November 2026
- Manuscript version: v2.1
- Status: Submitted

## Research Repositories

- GitHub: https://github.com/Meshaal-Mouawad/LEAP-Paper12-AI-Literacy
- Harvard Dataverse: https://doi.org/10.7910/DVN/VREIFC

<!-- SUBMISSION-STATUS-END -->
