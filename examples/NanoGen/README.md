# NanoGen

Generates **Z → μμ with Pythia 8** and writes the gen-level nanoAOD tables to
a flat NanoAOD file — the first end-to-end *process → NanoAOD* chain of this
build, and the first stage of the road towards full event simulation.

The chain, all standard CMSSW modules:

* `Pythia8GeneratorFilter` (on-shell Z production, `23:onIfAny = 13`,
  pythia's internal NNPDF 2.3 PDF — no LHAPDF data sets needed),
* `GenParticleProducer` on the unsmeared HepMC product, then the standard
  nano `GenParticlePruner` (`finalGenParticles`) and the `GenPart` flat
  table,
* AK4 gen jets (`InputGenJetsParticleSelector` + `ak4GenJets`) with a
  `GenJet` table,
* the `genWeight` table and `Generator` info table,
* `NanoAODOutputModule` writing `nanogen.root`.

The shipped `nanogen_cff` sequence is deliberately not loaded: it also runs
the Rivet-based particle-level tables and the pat jet-flavour machinery,
neither of which is part of this build.

Validated twice: a `GenZmumuChecker` plugin requires ≥ 80% of the events to
contain a status-1 μ⁺μ⁻ pair within 15 GeV of the Z mass, and
`python/nanogen_cfg_check.py` re-opens `nanogen.root` with **plain ROOT**
(the way an analysis would — no CMSSW) and re-finds the Z peak from the
`GenPart_*` branches.

It runs on both releases: 10_6 generates with Pythia 8.240, 20_1 with
8.317. The one difference in the configuration is the `GenPart` table's
lepton isolation column, which 20_1 computes from miniAOD's packed gen
particles; a job that starts from the generator has none, so the column is
dropped, as the shipped `customizeNanoGEN` does.

## The LHAPDF tune in a helper process (20_1)

`python/zmumu_lhapdf_extgen_cfg.py` generates the same Z → μμ events the
way CMS fragments do today, and checks them with the same
`GenZmumuChecker` (≥ 75% at the peak):

* the tune is a standard one, CUETP8M1, from the shipped
  `Pythia8CommonSettings` and `Pythia8CUEP8M1Settings` blocks. Its PDF,
  NNPDF2.3 QCD+QED LO, comes from LHAPDF (`Tune:preferLHAPDF = 2`), which
  Pythia reaches through a plugin it loads at run time,
  `libpythia8lhapdf6.so`;
* the generator runs in a helper process: `ExternalGeneratorFilter` starts
  `cmsExternalGenerator` and trades events with it over shared memory.

Neither is exercised by `nanogen_cfg.py`, which runs Pythia in the job
with its internal PDF. The job is there because the plugin once failed to
load on Linux: every job with such a tune, most CMS fragments, stopped at
Pythia's initialisation ("PDF initialization failed"), while
`nanogen_cfg.py` kept passing. When the helper fails, the job waits for
it for five minutes (the fragments' `_external_process_waitTime_`) before
it fails. 10_6 has no `ExternalGeneratorFilter`, so this job is 20_1
only.

## Herwig 7 (20_1 on Linux)

`python/zmumu_herwig_cfg.py` generates the same Z → μμ events with Herwig 7
instead, and asks the same `GenZmumuChecker` about them (≥ 75% at the
peak). The hard process (`MEqq2gZ2ff`, above 50 GeV like the Pythia jobs),
the angular-ordered parton shower, the cluster hadronisation and the decays
are Herwig's own, run inside `cmsRun` by `Herwig7GeneratorFilter`
(`GeneratorInterface/Herwig7Interface`): the module turns the parameter
sets of its configuration into a Herwig input file, has Herwig read that
into a run file, and generates from it.

It is a regression test for what the other two jobs do not touch:

* the interface linked against the release's Herwig and ThePEG, and Herwig
  finding its repository of defaults and loading its modules at run time,
  from the directory the fragments name as `${HERWIGPATH}` and the
  release's setup hook sets;
* ThePEG's LHAPDF interface with Herwig's default PDF sets, CT14 LO and
  NLO, which the dev shell provides. The settings are Herwig's defaults for
  LHC collisions, not a CMS tune: those ask for PDF sets the dev shell does
  not carry.

Herwig and ThePEG are nixpkgs' (7.3.0 on 2.3.0, where CMS builds its
releases with 7.2.2 on 2.2.2), built here on a HepMC 3 without its ROOT I/O
library ([flake.nix](../../flake.nix)). With nixpkgs' own builds this job
stopped before its first event: ThePEG's HepMC interface, which Herwig's
defaults load, brings `libHepMC3rootIO` into the process, and the ROOT
dictionary of that library declares `HepMC::FourVector` and its neighbours
as other names for the HepMC 3 classes - in the interpreter in which
CMSSW's dictionaries have declared the HepMC 2 classes of those names.

The job is in the 20_1 list only. nixpkgs has neither Herwig nor ThePEG
for macOS: there the release is without the interface, and the job says so
and generates nothing.

## PYQUEN with two seeds (20_1 on Linux)

`python/pyquen_seeds_cfg.py` runs PYQUEN (quenched jets in heavy-ion
collisions, Fortran on Pythia 6) twice in one job, from the release's own
fragment (`Pyquen_GammaJet_pt20_2760GeV_cfi`) and with two seeds, and has
`GenEventsDiffer` ([plugins/GenEventsDiffer.cc](plugins/GenEventsDiffer.cc))
fail the job if the two generate the same event.

They once did. Pythia 6 is a static library, and CMSSW replaces some of
its routines, among them `PYR`, which then draws from the job's random
engine. Which `PYR` a process uses is the dynamic loader's choice among all
the libraries that have one, and PYQUEN's plugin had come to carry Pythia's
own: the release linked with `--as-needed`, as scram does, without leaving
it out where a BuildFile says to
(`<flags REM_LDFLAGS="-Wl,--as-needed"/>`, in the plugins of PYQUEN and
HYDJET). Nothing failed. PYQUEN generated its events as before, the same
ones for every seed. HYDJET++, whose plugin had ten of Pythia's routines of
its own, followed its seed and generated other events than before. The five
other Fortran generators and Pythia 6 alone were not affected.

On a release without the Fortran generators, which is 10_6 and macOS, the
job says so and generates nothing.

## Building and running

From this directory, inside `nix develop .#cmssw_10_6_30` (10_6) or
`nix develop .#default` (20_1):

```bash
cmake -B build -S . -G Ninja
cmake --build build

export LD_LIBRARY_PATH=$PWD/build:$LD_LIBRARY_PATH
edmPluginRefresh $PWD/build

cmsRun python/nanogen_cfg.py
python3 python/nanogen_cfg_check.py
cmsRun python/zmumu_lhapdf_extgen_cfg.py   # 20_1
cmsRun python/zmumu_herwig_cfg.py          # 20_1; generates on Linux only
cmsRun python/pyquen_seeds_cfg.py          # 20_1; generates on Linux only
```

Expected output (the exact fractions vary with the seed and the Pythia
version; final-state radiation moves a fraction of the events below the
mass window). On 10_6:

```
173 of 200 events with m(mumu) within 15 GeV of the Z peak
nanogen.root: 200 events, 173 with a dimuon mass at the Z (86%)
nanoAOD readback OK
```

On 20_1: 169 of 200 (84%); the LHAPDF job: 174 of 200; the Herwig job: 168
of 200.
