# Compact reproducibility files

The three groups in manifest.json are exact-byte, synthetic simulation data. No controller settings or app defaults are changed. Files are small enough to check out with Git; no Git LFS, model download or private archives are required. The raw physics simulator itself is still required to recreate camera images or rerun motion. **These are inputs for the research CLI only, not Workbench import, training, or playback packages.** No GUI compatibility is claimed for the archive, individual NPZ/JSONL files, or telemetry.

Run from the repository root using the virtual environment from the [installation guide](../../docs/INSTALL.md). The temporary directory keeps outputs separate from existing experiments:

```bash
py="${LEKIWI_ROOT:-$HOME/projects/lekiwi}/.venv/bin/python"
out="$(mktemp -d)"
export PYTHONPATH=extension OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
```


- **T5 pair.** In the repository root, run the two commands below to recompute raw numbers. Both commands print a scoring JSON without importing files or rerunning physics. This synthetic held-out example is not demonstration training data: original `passed: false` (37.595 mm, 23.763°); candidate `passed: true` (17.959 mm, 3.842°). Do not infer success for an entire perturbation box, closed loop vision, or hardware.

      "$py" scripts/check-lekiwi-continuous.py evidence/public-research/t5-pair/baseline/t5-seed-27011 --recheck
      "$py" scripts/check-lekiwi-continuous.py evidence/public-research/t5-pair/candidate/t5-seed-27011 --recheck

- **Recovery, no renderer required.** Twelve episodes contain previously measured vision+TCP and separate scoring labels. Optional raw picture names are historical annotations, not included. Pilot and evaluation produce `$out/recovery-pilot.json` and `$out/recovery-result/summary.json`, respectively; the archived inputs lock two valid observations for both recovery and change confirmation. Use a fresh temporary output path:

      "$py" -m srtp_lekiwi.vision_contact_recovery pilot --input evidence/public-research/vision/contact-input --freeze "$out/recovery-pilot.json"
      "$py" -m srtp_lekiwi.vision_contact_recovery evaluate --input evidence/public-research/vision/contact-input --freeze "$out/recovery-pilot.json" --output "$out/recovery-result"

- **Shadow timing qualification.** Direct the opt-in pilot at the archived calibration files. Under the verified research setup, the 99 eligible frames regenerate the 1.0 mm calibration. The same command also runs a **new host-specific timing pilot**; if it completes it writes `$out/shadow-pilot/pilot-report.json` and `freeze.json`. Continue with the heldout only when `freeze.json` has a non-null `selected` profile; the sample does not certify a new host. This proof is non-actuating, not visual closed loop:

      MUJOCO_GL=egl "$py" -m srtp_lekiwi.vision_shadow_optimization pilot --calibration-run evidence/public-research/vision/margin-calibration-input --output "$out/shadow-pilot"

Read manifest.json for exact-byte provenance and hashes. This pack makes no new license grant over project/user data. It contains no copy of the upstream asset bundle; consult the respective repository for upstream licensing.
