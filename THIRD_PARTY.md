# Model inputs and dependencies

LSxHunter’s Engine Sim parts library supplied the starting point for the fictional 6.0 L V8. The LQ9-style and 317 labels describe the example. The lab does not include the original parts database or cylinder head flow tables.

The stock cam uses the duration, lift and lobe separation values from the Engine Sim entry for GM part 12561721. That entry credits PerformanceTrucks.net. See [nonnieselman’s cam specification comparison, post 8](https://www.performancetrucks.net/forums/gm-engine-exhaust-performance-21/lq4-cam-specs-429160/) from November 19, 2008. The post lists several applications with differing figures. The lab uses one fixed example, with a model assumption for intake centerline.

The 4L60E, 4L80E, 6L80 and 6L90 options select fixed gear ratios in `vvl/model.py`. Treat them as simulation presets. No manufacturer certification or endorsement is implied.

Python 3.11 is supplied separately under the Python Software Foundation license. The GUI uses tkinter and the Tcl/Tk installation supplied with Python. Their own licenses apply. The repository does not bundle an interpreter, external solver, firmware or measured dataset.
