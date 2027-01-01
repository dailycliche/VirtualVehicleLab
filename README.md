# Virtual Vehicle Lab

Compare a cam swap and a tune on a simulated 6.0 L V8. In the supplied example, the cam swap raised peak power by **28.84 kW**. Retuning the engine added **1.72 kW** to the peak. At 3,500 RPM, both versions with the new cam produced **494.80 N·m** of torque to two decimal places.

These figures describe one fictional engine in version 1.0.1.dev2. They cannot predict the gain on a vehicle.

## Run the example

Use 64-bit Python 3.11 with Tk on Windows. The lab runs offline. From the repository root, choose a new project folder and run the following commands.

```text
python -B -m vvl demo --project projects/FirstRun
python -B -m vvl gui --project projects/FirstRun
```

In **Compare**, choose **Saved dyno**. To reopen the project later, run only the second command. The demo refuses to append to an existing project.

## Read the dyno results

| Run | Revision | Configuration | Peak power (kW) | Torque at 3,500 RPM (N·m) |
| ---: | ---: | --- | ---: | ---: |
| 6 | 0 | Stock engine and tune | 237.04 | 473.79 |
| 7 | 1 | Replacement cam, stock tune | 265.87 | 494.80 |
| 8 | 2 | Replacement cam, revised tune | 267.60 | 494.80 |

Compare runs 6 and 7 to see the effect of changing the cam while keeping the original calibration. Then compare runs 7 and 8 to see what changed when the model recalculated the volumetric efficiency table and set the idle targets to 800 RPM.

**Why check a fixed engine speed?** Each peak is the highest sampled crankshaft power in that run. The peaks occur near the upper end of the sweep, so they tell you little about torque halfway through it. At the midpoint, the cam swap added 21.01 N·m. The results before and after retuning differ by less than 0.002 N·m there.

### How the comparison was made

The demo runs three revisions in each of eight scenarios. All 24 combinations completed. The table uses all three runs from the Dyno scenario. The other seven scenarios simulate different operating conditions and do not contribute to these peaks.

Each 16-second sweep starts at 1,000 RPM with full throttle and 98 kPa manifold pressure. The model samples every 50 ms, stopping one step before 6,000 RPM. All 320 samples per run were present. The fixed-speed comparison uses the sample at 8 seconds. Differences were calculated before rounding.

The comparison at 3,500 RPM illustrates one point on the curve. The 320 samples follow the same engine through a sweep. They cannot estimate variation across engines or provide a confidence interval for real vehicles.

### Check the numbers

Open `projects/FirstRun/reports/2.json` and look under `scenarios` → `Dyno` for each run’s `peak_kW`. To print the torque values in the table, close the GUI and run this Python code from the repository root.

```python
from vvl.store import Project

project = Project("projects/FirstRun")
for run_id in (6, 7, 8):
    rows = project.get(run_id)["rows"]
    point = next(row for row in rows if row["rpm"] == 3500)
    print(run_id, len(rows), round(point["torque_Nm"], 2))
```

To inspect the revision history and replay the tuned engine at cruise, run the following commands.

```text
python -B -m vvl history --project projects/FirstRun
python -B -m vvl run --project projects/FirstRun --rev 2 --scenario Cruise
```

### Software checks

On Windows x64 with CPython 3.11.9, all 62 automated tests passed with no skips. The suite includes scripted window checks and a test that an existing project survives a second demo attempt. Run `python -B -m unittest -v` from the repository root to repeat the checks. See [the model](vvl/model.py) for the presets and [the demo](vvl/workflow.py) for the run order.

## Working with your own project

Launch the GUI with a new folder to start from stock. **Build & cam** changes hardware. **Calibration** edits tables. Use **History** to return to an earlier revision before trying a different change.

Keep one writer per project. If a second window saves a change, reopen the project before editing. Back up the entire folder, including `history.json` and `objects`. Open older projects with the version that created them. The reader checks version and content before replaying saved results.

For an import or comparison you might need to retry, run `python -B -m vvl repeat-anchor --project projects/FirstRun` first. Pass the returned string without its JSON quotes as `--repeat-from` on the command and its retries. Get a fresh value for each new operation.

## What stays local

CSV imports can retain the original observations. Keep project folders and reports out of Git. The synthetic CSV comes from the same model as the demo, so agreement cannot establish physical accuracy.

The signal bus simulates traffic in memory. LAB1 files belong to the lab’s fictional example. The lab has no vehicle interface and cannot flash a controller.

## Credits and support

[LSxHunter](https://github.com/dailycliche) developed the model using earlier Engine Sim work. See [credits](AUTHORS.md), [preset origins and dependencies](THIRD_PARTY.md), [contributing](CONTRIBUTING.md) and [private reporting](SECURITY.md).

[Mozilla Public License 2.0](LICENSE) · [Notices](NOTICE.md)
