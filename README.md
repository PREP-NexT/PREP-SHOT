<p align="center">
  <a href="https://prep-next.github.io/PREP-SHOT/en/latest/">
    <img src="https://user-images.githubusercontent.com/50036800/221886195-3113531b-f9c4-4c6a-bb66-612c8b9c3d9a.png" width="550" alt="PREP-SHOT logo">
  </a>
</p>

<p align="center">
  <a href="https://www.python.org/"><img alt="Build" src="https://img.shields.io/badge/Made%20with-Python-1f425f.svg?color=purple"></a>
  <a href="https://github.com/PREP-NexT/PREP-SHOT"><img src="https://img.shields.io/github/contributors/PREP-NexT/PREP-SHOT.svg" alt="GitHub contributors"></a>
  <a href="https://github.com/PREP-NexT/PREP-SHOT"><img src="https://img.shields.io/github/issues/PREP-NexT/PREP-SHOT.svg" alt="GitHub issues"></a>
  <a href="https://twitter.com/PREPNexT_Lab"><img src="https://img.shields.io/twitter/follow/PREPNexT_Lab.svg?label=Follow&style=social" alt="Twitter Follow"></a>
  <a href="https://github.com/PREP-NexT/PREP-SHOT"><img src="https://img.shields.io/github/license/PREP-NexT/PREP-SHOT.svg" alt="License"></a>
  <a href="https://github.com/PREP-NexT/PREP-SHOT"><img src="https://badges.frapsoft.com/os/v1/open-source.svg?v=103" alt="Download"></a>
  <a href="https://prep-next.github.io/PREP-SHOT/"><img src="https://github.com/PREP-NexT/PREP-SHOT/actions/workflows/static.yml/badge.svg?branch=main" alt="Documentation Status"></a>
  <a href="https://colab.research.google.com/github/PREP-NexT/PREP-SHOT/blob/main/doc/source/Quickstart.ipynb"><img src="https://colab.research.google.com/assets/colab-badge.svg" alt="Google Colab (Quickstart)"></a>
</p>

<p align="center">
  <a href="#overview">Overview</a> |
  <a href="#key-features">Features</a> |
  <a href="#getting-started">Quick Start</a> |
  <a href="#how-to-contribute">Contribute</a> |
  <a href="#roadmap">Roadmap</a> |
  <a href="#citing-prep-shot">Citation</a>
</p>

## Overview

**PREP-SHOT** (**P**athways for **R**enewable **E**nergy **P**lanning coupling **S**hort-term **H**ydropower **O**pera**T**ion) is a transparent, modular, and open-source energy expansion model, offering advanced solutions for multi-scale, intertemporal, and cost-effective expansion of energy systems and transmission lines. It's developed by [Zhanwei Liu](https://www.researchgate.net/profile/Zhanwei-Liu-4) and [Xiaogang He](http://hydro.iis.u-tokyo.ac.jp/~hexg/) from the [PREP-NexT](https://github.com/PREP-NexT) Lab at the [National University of Singapore](https://nus.edu.sg/).
![PREPSHOT_Update07](https://github.com/user-attachments/assets/4b3bd966-39c3-4845-b4c2-8c5e5c0b93a5)
For more information, please visit the [Official Documentation](https://prep-next.github.io/PREP-SHOT/en/latest/).

This project is licensed under the [GNU General Public License 3.0](https://github.com/PREP-NexT/PREP-SHOT/blob/main/LICENSE).

## Why the Name?

The clean energy transition is our new moonshot to combat climate change – an ambitious 'shot' yet achievable. We're up to the challenge, which is why we developed PREP-SHOT to prepare us for this long shot.

## Key Features

- Multi-zone, multi-year capacity expansion (CEM) and rolling-horizon production cost modeling (PCM), supporting both LP and optional clustered MILP unit commitment.
- Cost minimization while meeting demand, operating reserve, carbon policy, DC optimal power flow (DC-OPF with optional N-1 security), piecewise heat-rate, project finance, and cascading hydropower constraints.
- Adjustable operation on hourly-spaced time steps.
- Input data in long-format ("tidy") CSV format and output data in ``NetCDF`` (via [Xarray](https://docs.xarray.dev/en/stable/)) and Excel formats.
- Support for multiple CPU and GPU solvers — including [HiGHS](https://highs.dev/), [Gurobi](https://www.gurobi.com/), [COPT](https://www.copt.de/), and [MOSEK](https://www.mosek.com/) via [PyOptInterface](https://github.com/metab0t/PyOptInterface), plus GPU-accelerated [NVIDIA cuOpt](https://docs.nvidia.com/cuopt/) and custom matrix solver plugins (`prepshot.solvers`).
- Allows input of multiple scenarios for specific parameters.
- A pure Python program, leveraging [pandas](https://pandas.pydata.org/) and [Xarray](https://docs.xarray.dev/en/stable/) for simplified complex data analysis and extensibility.

## Getting Started

The fastest way to try PREP-SHOT is in a hosted notebook -- click the Colab badge above to run [`doc/source/Quickstart.ipynb`](doc/source/Quickstart.ipynb) in your browser. A full solve + plot finishes in about five minutes.

For a more realistic case study, see [`examples/southeast_asia/SoutheastAsia.ipynb`](examples/southeast_asia/SoutheastAsia.ipynb) -- a walkthrough of the Lower Mekong basin dataset that ships with PREP-SHOT (5 countries, 57 cascading hydropower stations, 2030 carbon cap).

For a local setup follow the steps below.

1. Clone the repo

    ```bash
    git clone https://github.com/PREP-NexT/PREP-SHOT.git
    ```

2. Install the dependencies

    ```bash
    cd PREP-SHOT
    conda create -n prep-shot python=3.11 -y
    conda activate prep-shot
    pip install -e .
    ```

    Requires Python 3.10–3.13 (`pip install -e .` installs PREP-SHOT in editable mode together with all runtime dependencies from `pyproject.toml`; you can also install dependencies directly via `pip install -r requirements.txt`).

    To install a specific release directly from GitHub without cloning, use `pip install git+https://github.com/PREP-NexT/PREP-SHOT@<tag>` (PyPI publishing is configured via `.github/workflows/publish.yml`).

3. Run your first model

    To scaffold a minimal, self-contained 2-zone starter scenario anywhere on disk (ideal when installed as a package without cloning `examples/`):

    ```bash
    prepshot init my_case
    cd my_case
    prepshot                   # capacity expansion (CEM)
    python -m prepshot.pcm .   # rolling-horizon dispatch (PCM)
    ```

    Or pick one of the 10 full scenarios shipped under `examples/` (`config.json` + `params.json` + `input/`):

    ```bash
    cd examples/three_zone     # or southeast_asia, thailand
    python -m prepshot
    ```

    For rolling-horizon PCM scenarios (such as `thailand_pcm`, `pjm5`, `rts79`, `rts96`, `cambodia`, `laos`, `pypsa_germany`), use the PCM driver:

    ```bash
    cd examples/pjm5           # or thailand_pcm, rts79, ...
    python -m prepshot.pcm .
    ```

    Equivalent entry points: `prepshot` (console script) or `python /path/to/run.py .`.

This example is inspired by real-world data. For a hands-on walkthrough, see the [Quickstart](https://prep-next.github.io/PREP-SHOT/en/latest/Quickstart.html) in our documentation.

By default, PREP-SHOT uses the open-source [HiGHS](https://highs.dev/) solver. Solver-specific parameters are configured under `solver_parameters` in the scenario's `config.json`. Supported backends include:

+ **PyOptInterface (CPU)**: [HiGHS](https://highs.dev/) (default), [Gurobi](https://www.gurobi.com/), [COPT](https://www.copt.de/), [MOSEK](https://www.mosek.com/), and Xpress
+ **Direct-CSR Matrix Backends (GPU / CPU)**:
  + [NVIDIA cuOpt](https://docs.nvidia.com/cuopt/) (GPU-accelerated LP via `PDLP` / `Barrier` / `DualSimplex` / `Concurrent`, and MILP)
  + `highs_matrix` (`highspy` direct CSR via `pip install -e .[highs-matrix]`) and `scipy`
  + **External solver plugins** auto-discovered via the `prepshot.solvers` Python entry-point group (or `prepshot.backends.register_driver()`)

For example, to solve a scenario on an NVIDIA GPU with cuOpt:

```json
"solver_parameters": {
    "solver": "cuopt",
    "method": "PDLP",
    "tol": 1e-6,
    "time_limit": 300
}
```

## 🤝 How to Contribute

To contribute to this project, please read our [Contributing Guidelines](https://prep-next.github.io/PREP-SHOT/en/latest/Contribution.html).

## Versioning

We use [SemVer](http://semver.org/) for versioning. For the versions available, see the [releases on this repository](https://github.com/PREP-NexT/PREP-SHOT/releases).

## Citing PREP-SHOT

See the [Citation Guide](https://prep-next.github.io/PREP-SHOT/en/latest/Citations.html).

Please use the following logo if you use PREP-SHOT:

![PREP-SHOT_logos_QR](https://github.com/user-attachments/assets/7927c510-d756-4b4e-80dc-38d8272d9a3e)


If you use PREP-SHOT in a scientific publication, we would appreciate citations. You can use the following BibTeX entry:

```bibtex
@article{liu2023,
  title = {Balancing-oriented hydropower operation makes the clean energy transition more affordable and simultaneously boosts water security},
  author = {Liu, Zhanwei and He, Xiaogang},
  journal = {Nature Water},
  volume = {1},
  pages = {778--789},
  year = {2023},
  doi = {10.1038/s44221-023-00126-0},
}
```

## Contact Us

If you have any questions, comments, or suggestions that aren't suitable for public discussions in the Issues section, please feel free to reach out to [Zhanwei Liu](mailto:liuzhanwei@u.nus.edu).

Please use the GitHub Issues for public discussions related to bugs, enhancements, or other project-related discussions.

## Roadmap

- [x] [`PyOptInterface`](https://github.com/metab0t/PyOptInterface)-based low-memory and fast modelling engine
- [x] Pluggable direct-CSR matrix solver backends ([NVIDIA cuOpt](https://docs.nvidia.com/cuopt/) GPU support and `prepshot.solvers` plugin discovery)
- [x] DC optimal power flow (DC-OPF with optional N-1 security), multi-product operating reserves, clustered unit commitment (MILP), piecewise-linear heat rates, project finance/WACC, and rolling-horizon PCM
- [x] Support for input of cost–supply curves of technologies
- [ ] Support for expanding conventional hydropower plants
- [ ] Support for refurbishing conventional hydropower plants to pumped-storage schemes
- [ ] Support for refurbishing carbon-emission plants to carbon capture and storage (CCS) schemes

## Disclaimer

The PREP-SHOT model is an academic project and is not intended to be used as a precise prediction tool for specific hydropower operations or energy planning. The developers will not be held liable for any decisions made based on the use of this model. We recommend applying it in conjunction with expert judgment and other modeling tools in a decision-making context.

---

## Repo Activity
![Repo Analytics](https://repobeats.axiom.co/api/embed/159a603ee4c6124a5addc35d47b3cb02e3fc39f0.svg "Repo analytics")

## ⭐ Star History

[![Star History Chart](https://star-history.dera.page/svg?repos=PREP-NexT/PREP-SHOT&type=Date)](https://star-history.dera.page/#PREP-NexT/PREP-SHOT&Date)
