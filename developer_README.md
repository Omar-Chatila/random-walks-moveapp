# MoveApps Python Software Development Kit (SDK)
test
This documentation provides a short introduction to the [MoveApps](https://www.moveapps.org) **Python SDK**.

As a first step, and before your read this, you should have used this GitHub template to create a copy of it in your personal space and named the repository as your App will be named in MoveApps (please adhere to our convention of Title Case, e.g. My New App).

**The [MoveApps User Manual](https://docs.moveapps.org/#/create_py_app) provides a step-by-step explanation of how to create an App.** Please carefully follow these steps when creating a MoveApps App.


## Files in the SDK/template

This template is designed according to a file structure that is necessary for your App to run in your local development environment similar to the way it will run in the MoveApps environment later. Please contain the structure and only change/add files as necessary for your App's functionality. Take a look at the [overview image in the User Manual](https://docs.moveapps.org/#/create_py_app) to see which files can be changed and which should remain as is for simulation of the behaviour on MoveApps on your local system.

Here you find an overview of the files and their function in the SDK:

1. `./app/app.py`: must be modified by the developer. This is the entrypoint for your App logic. MoveApps will call this class during a Workflow execution which includes your App. The class must be named `App` and the file must be named `./app/app.py`, do not alter it. See [Step 4](https://docs.moveapps.org/#/create_py_app#step-4-develop-the-app-code-locally-within-the-template) in the User Manual.
1. `./appspec.json`: must be modified by the developer. This file defines the settings and metadata of your App. See [Step 7](https://docs.moveapps.org/#/create_py_app?id=step-7-write-app-specifications) in the User Manual.
1. `./environment.yml`: must be modified by the developer. Definition of the dependencies of your App. We use `conda` as library manager. See [Step 8](https://docs.moveapps.org/#/create_py_app?id=step-8-store-environment-dependencies) in the User Manual.
1. `./README.md`: must be modified by the developer. Provided template for the documentation of the App (see [Step 9](https://docs.moveapps.org/#/create_py_app?id=step-9-write-a-documentation-file) in the User Manual).
1. `./tests/**`: must be modified by the developer. Location for *Unit Tests*. See [Step 6](https://docs.moveapps.org/#/create_py_app?id=step-6-unit-tests) of the User Manual.
1. `./sdk.py`: use for App testing. The main entrypoint of the SDK. Use it to execute your App in your compiler (e.g. PyCharm).
1. `./app-configuration.json`: adjust for App testing. The configuration/settings file of your App (in [JSON](https://www.w3schools.com/js/js_json_intro.asp) format - must correspondent with the `settings` of your `appspec.json`, see [MoveApps parameters](https://docs.moveapps.org/#/copilot-python-sdk.md#moveapps-parameters) for an example). See [Step 5](https://docs.moveapps.org/#/create_py_app?id=step-5-test-your-app-locally)
1. `.env`: adjust for App testing. defining the SDK Runtime environment, see below. See [Step 5](https://docs.moveapps.org/#/create_py_app?id=step-5-test-your-app-locally)
1. `./resources/**`: use for App testing. Resources of the SDK
   1. `auxiliary/**`: Simulates the usage of [*auxiliary files*](https://docs.moveapps.org/#/auxiliary). You can put files into this folder to simulate an App run with provided/user-uploaded files. 
   1. `output/**`: The output data (`output.pickle`) that will be passed on to the next App in a Workflow and other output files (artifacts) that your App may produce will be stored here. See [*producing artifacts*](https://docs.moveapps.org/#/copilot-python-sdk?id=producing-artifacts) for more information.
   1. `samples/**`: Collection of sample App input data. You can use these data to test an App run with real input.


## SDK runtime environment

Critical parts of the SDK can be adjusted by `environment variables`. Keep in mind that these variables are only changeable during App development and not during an App run on MoveApps. They are predefined with sensible defaults - they should work for you as they are.  While testing your App you will want to modify the SOURCE_FILE variable to either call the different example data sets provided in the template or other data sets that you want to use to test your App.

- `SOURCE_FILE`: path to the input file for your App.
- `CONFIGURATION_FILE`: path to the configuration/settings file of your App (in [JSON](https://www.w3schools.com/js/js_json_intro.asp) format - must correspondent with the `settings` of your `appspec.json`, see [MoveApps parameters](https://docs.moveapps.org/#/copilot-python-sdk.md#moveapps-parameters) for an example of the `app-configuration.json` file).
- `PRINT_CONFIGURATION`: prints the configuration your App receives (`yes|no`)
- `MASK_SETTING_IDS`: A comma-separated list of setting IDs whose values will be hidden in the SDK logs

You can adjust these environment variables by adjusting the file `./.env`.


### Local SDK installation

The development reference is the sibling checkout `../RW-Python-gitlab`,
with sibling `kernelcma`, `environmentcma`, `hmmcma`, and `segmentationcma`
repositories. After creating/updating the Conda environment, explicitly
replace the Git-installed packages with these local sources:

```bash
conda activate moveapps-randomwalks-sdk
bash scripts/install-local.sh
python sdk.py
```

The installer forces a rebuild because different Random Walks revisions
can share the same package version. It uses the CPU backend for portability.
It installs local CMA packages without resolving their Git URL dependencies,
then runs `pip check`; the environment must already contain their third-party
dependencies. An optional argument selects a different parent directory.

`environment.yml` pins Python package commit `4e52972` (version `1.0.3`), which
pins native backend commit `7183901`. Both default to CPU builds
(`-DENABLE_CUDA=OFF`); CUDA remains an explicit opt-in. The geographic-walk and
location-error modules are included in this package revision.

Publish in dependency order so fresh MoveApps installations can resolve every
pinned commit:

1. Push `main` from `~/CLionProjects/CLionProjects/random-walks`.
2. Push `dev` from `~/PycharmProjects/PycharmProjects/RW-Python-gitlab`.
3. Push this MoveApp repository.

Updating the environment can replace locally installed sources; rerun the local
installer afterwards. Do not remove sibling projects' local changes when updating.

The interpolation pipeline reuses input annotations or calls `annotate_behavior()`
with HMM features `TURN_ANGLE` and `SPEED`, then `get_kernels(kernel_config=...,
state_col=...)`, then `generate_walks()`. Uploaded kernel bundles replace the
kernel-fitting step and preserve the exported model duration. `app/kernel_io.py`
uses the portable bundle format from `transition_kernels_moveapp/app/kernel_io.py`.
The current base package has no public preparation-only or bundle-loading API;
`KernelBundle.apply_to()` uses its common preprocessing method and installs the
same kernel fields as `get_kernels()`.

`app/walker.py` filters empty kernel fits before the backend attempts radius
inference, so states with insufficient steps do not discard valid kernels from
other states. It also adds the final interpolation anchor when upstream's `iloc[::n]`
selection omits it. This narrow override of the backend's private step-selection
method is covered by stride tests and should be removed once upstream retains
the final observation. `app/trajectory.py` restores original fixes and the input
CRS, since the current backend's merge alone does not retain every observation.
The App works on a private geographic copy to avoid modifying workflow inputs.

Run the complete test suite in the prepared environment:

```bash
python -m pytest -q
```

For checking directly against the sibling development sources (using an environment
with their dependencies and the compiled native library available):

```bash
PYTHONPATH=../RW-Python-gitlab python -m pytest -q
```

Tests exercise both kernel models with the native C interpolation backend and
uploaded kernel metadata, replacing external terrain downloads with synthetic
terrain. Additional tests cover settings, final anchors, CRS restoration,
observation preservation, interpolated UTM coordinates and error handling.
An additional local smoke check exercised real kernel fitting for both models,
with existing annotations and internal HMM annotation, on 60 synthetic projected
fixes (terrain downloads and walk generation replaced).
The Docker unit-test recipe uses
pytest, including the SDK's unittest-style tests.


## MoveApps App Bundle

Which files will be bundled into the final App running on MoveApps?

- everything in `./app/**`
- your conda environment definition `./environment.yml`
- all directories defined in your `appspec.json` at `providedAppFiles` 
- the file ./appspec.json will be used to build and create the metadata of your App
- the file ./README.md will be reference to for the documentation of your App

Nothing else.


## Synchronization of your App repository with this template

This template includes a _GitHub action_ to keep your copy synchronized with the original template. Take a look at the [documentation](https://docs.moveapps.org/#/manage_Pyapp_github#keep-your-repositories-up-to-date-sync-with-templates) and make sure to keep your repository up-to-date.
