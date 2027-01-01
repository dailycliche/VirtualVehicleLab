# Contributing to Virtual Vehicle Lab

Start with a new project. Record the revision, scenario and units so another person can repeat the run. For a model change, show the same run before and after the edit. Include a case that should stay unchanged.

Run `python -B -m unittest -v` from the repository root on Windows with Python 3.11 and Tk. The suite uses temporary folders and opens hidden windows. For changes to the plot, open the README demo and check that **Saved dyno** restores runs 6, 7 and 8.

Use small generated inputs in tests. Keep project histories, imported logs and binaries out of Git.

## Contribution terms

By submitting a contribution you confirm that you have permission to provide it under MPL-2.0. Identify any third-party material, its source and applicable terms before submission. Preserve notices and use original synthetic cases. Keep private data and external project history out of commits.
