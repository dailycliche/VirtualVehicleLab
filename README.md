# Virtual Vehicle Lab

What changes when you swap the cam in a 6.0 L V8? Virtual Vehicle Lab lets you run the same engine before the swap, after the swap and after a tune. Open the saved runs on a virtual dyno and compare torque at the same RPM.

The lab runs offline on Windows with 64-bit Python 3.11 and Tk. The example engine is fictional. Its output describes the model and cannot predict a vehicle’s performance.

## Run the cam comparison

Run these commands from the checkout. The demo refuses to append to an existing project. To view a previous run, use the GUI command alone.

```text
python -B -m vvl demo --project projects/FirstRun
python -B -m vvl gui --project projects/FirstRun
```

Open **Compare** and choose **Saved dyno**. These are the peak power figures for the supplied example in 1.0.1.dev2, rounded to two decimals.

| Revision | Configuration | Dyno run | Peak kW |
| --- | --- | --- | ---: |
| 0 | Stock | 6 | 237.04 |
| 1 | Cam swap | 7 | 265.87 |
| 2 | Same cam with revised tune | 8 | 267.60 |

Compare runs 6 and 7 to isolate the cam change. Then compare 7 and 8 to see what the tune added. The peaks can occur at different speeds. Use the graph to check whether the gain holds at the RPM you care about.

The demo saves all three revisions across eight scenarios. Look in `projects/FirstRun/reports/2.json` for the numbers behind the plots. To replay the tuned version at cruise, close the GUI and run the following commands.

```text
python -B -m vvl history --project projects/FirstRun
python -B -m vvl run --project projects/FirstRun --rev 2 --scenario Cruise
```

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
