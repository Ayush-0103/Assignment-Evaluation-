# File inventory

Located by recursive search, without moving/renaming/modifying any original file.

## Main submission input workbook (used for ingestion)

`C:\Users\dell\OneDrive\Desktop\converting agent\APPROVED ASS.xlsx`

- Title row: "Techno India - Mentor Dashboard"
- 1,058 real submission rows, 19-column platform export
- Byte-identical copies also exist at:
  - `C:\Users\dell\OneDrive\Desktop\APPROVED ASS (1).xlsx`
  - `C:\Users\dell\OneDrive\Desktop\Evaluation Engine\APPROVED ASS.xlsx`
  - (same MD5: `6c98b43e961bbb3bb1e015bb1f57869e`)
- This is the file Stage 1 reads. The copies are untouched duplicates, not alternate datasets.

## Reference material (not used as ingestion input)

- `PS - Description and Key Points.docx`
  (at `Desktop\` and `Desktop\Evaluation Engine\`, identical, MD5 `b0ff57fd895a883de6cdcba35ec75f39`)
  Problem-statement descriptions/key points. Useful later for enriching evaluation
  context, not for Stage 1 ingestion.

- `Evaluation Engine\AI-Assignment-Evaluation\Project_Context\Tracker _- AI Assignment Evaluation – Completion Plan.xlsx`
  A project task tracker (Step/Task/Start date/Target date/Status/Notes). Not submission
  data - do not confuse with the input workbook.

- `Evaluation Engine\AI-Assignment-Evaluation\Project_Context\Daily_Updates\Day_1\Day_1_Dataset_Validation.xlsx`
  A prior validation report run against this exact dataset (via the existing evaluation
  engine's own test tooling). Documents known data-quality findings: 0 duplicate
  submission keys under its key definition, 1 repeated submission, some PS ID collisions,
  team-name-alone is not a safe unique id. Useful context; re-derived independently here
  rather than trusted blindly (see Stage 1 results in `docs/ARCHITECTURE.md`).

- `Evaluation Engine\AI-Assignment-Evaluation\TF-Ai-evaluation\data\input\Techno India - Mentor Dashboard.xlsx`
  A **synthetic** test fixture belonging to the existing evaluation engine's own test
  suite (13 rows, explicitly marked "(SYNTHETIC...)" in its title). Same header shape as
  the real workbook, but fabricated content - not a real dataset, not used here.

## Not modified

No file listed above was moved, renamed, or edited.
