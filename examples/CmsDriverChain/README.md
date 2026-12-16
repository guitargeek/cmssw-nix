# CmsDriverChain

A standard Run 3 Monte Carlo production, as `cmsDriver.py` writes it: no
hand-written configuration, only the four commands the release validation
would use for a 2024 single-muon sample
([python/chain.py](python/chain.py)).

| step | cmsDriver `-s` | output |
| --- | --- | --- |
| 1 | `GEN,SIM` (`SingleMuPt10_pythia8_cfi`, 10 events) | `step1.root` |
| 2 | `DIGI:pdigi_valid,L1,DIGI2RAW,HLT:@relval2024` | `step2.root` |
| 3 | `RAW2DIGI,L1Reco,RECO,RECOSIM,PAT` | `step3.root`, `step3_inMINIAODSIM.root` |
| 4 | `NANO` | `step4.root` |

all with `--era Run3_2024 --conditions auto:phase1_2024_realistic
--geometry DB:Extended`. The configurations are the release's standard
sequences in full: the whole Run 3 L1 emulation (CICADA and the EMTF
network included), the 2024 HLT menu, the complete reconstruction with its
TensorFlow and ONNX networks (the tracking DNNs, mkFit, DeepTau), the
alpaka modules on the CPU backend, PAT, and NanoAOD with
its Rivet particle-level and TauSpinner tables.

## What the check does

`nix flake check` (and `examples/run_all.sh`) runs the four
`python/step<N>_offline_cfg.py` jobs. Each one runs `cmsDriver.py` for its
step, loads the configuration it wrote, and runs it **without events and
without the conditions database** (`chain.offline`): the input is replaced
by an `EmptySource`, `maxEvents` set to 0, and the ES sources that read
the conditions database dropped (the `GlobalTag`, and step 2's `l1ugmtdb`,
which the L1 muon trigger connects to Frontier on its own), because the
build sandbox has no network.

That is still most of what can go wrong. Constructing the job translates
every parameter of the configuration into its C++ `ParameterSet` — every
`FileInPath` resolved, so every data file the configuration names must be
there — constructs every scheduled module and every ES module, and runs
their `beginJob`: a missing plugin, a missing data file, a parameter the
module does not accept, a model that fails to load all fail the check. What
it cannot see is what needs events or conditions: the physics, and a crash
on the first event. On Linux step 3 had one, in the first TensorFlow network
it ran (the track selection DNN), which only the full chain below showed;
the HLT job of [MuonGunDigi](../MuonGunDigi) now runs a network in the same
situation, with events and in the sandbox.

## The full chain

[run_chain.sh](run_chain.sh) runs the same four configurations for real,
conditions from the global tag over Frontier (it needs network access to
`cmsfrontier.cern.ch`), and checks the NanoAOD with plain ROOT
([python/nano_check.py](python/nano_check.py)):

```sh
nix develop .#with-reco-data
examples/CmsDriverChain/run_chain.sh /tmp/chain
examples/CmsDriverChain/run_chain.sh /tmp/chain4 4     # on four threads
```

On an M-series MacBook, 10 events:

| step | time | output |
| --- | --- | --- |
| 1 GEN-SIM | 77 s | 0.2 MB |
| 2 DIGI-L1-DIGI2RAW-HLT | 102 s | 5.5 MB |
| 3 RECO-PAT | 199 s | 4.0 MB RECO, 1.3 MB MiniAOD |
| 4 NANO | 53 s | 1.2 MB, 1254 branches |

All 20 generated muons (the gun fires a pair per event) come out of the
NanoAOD as reconstructed muons, with a median |Δpt|/pt of 1.1%. The jobs
spend most of their time waiting rather than computing (step 3: 52 s of CPU
in 199 s), most likely for the conditions, a couple of thousand payloads a
step fetched one by one from CERN, which a CMS site would serve from its
squid.

On x86_64-linux the chain runs the same way (10 events, on the integration
build of 2026-12-11: 1,259 branches): 20 of 20 muons, with a median
|Δpt|/pt of 1.5%. No times for it: the machine was building a release at
the same time.

On four threads (`run_chain.sh /tmp/chain4 4`) it is 20 of 20 again, with a
median of 0.9% in one run and 1.0% in the next: other events each time,
since every stream draws its own random numbers and which stream takes
which event is not fixed. That run is worth having. Step 3 on four threads
showed two things that one thread had not: the cut parser of
`GenParticlePruner`, which crashed in the first events until boost was
compiled thread-safe ([gen/CMakeLists.txt](../../gen/CMakeLists.txt)), and,
with the hooks of TensorFlow's abseil and the release's crossed on purpose,
the hang in the track selection network that the HLT job of
[MuonGunDigi](../MuonGunDigi) now checks for.

Two things to know about it:

* **Frontier without a squid.** The site configuration
  ([gen/site-local-config.xml](../../gen/site-local-config.xml)) connects
  to the CERN servers directly. The e/gamma regression payloads are large,
  and with the client's default timeouts (5 s to connect, 10 s to read)
  step 3 failed on them in two runs out of three; the configuration raises them to
  30 and 60 s. A run can still fail on a dropped connection; run it again.
* **The forward shower libraries.** The release this job runs against has
  Run 2's HF and Castor shower libraries, not the Run 3 HF library a
  `Run3_2024` simulation reads; step 1 switches the libraries off
  (`--customise_commands`), as [MuonGunSim](../MuonGunSim) does. Nothing in
  this sample reaches the forward calorimeters.

## The data

The standard sequences read some 1.5 GB of trained models and weight files
from cms-data — b-tagging, e/gamma identification, DeepTau, DeepMET, the
NanoAOD MVAs, the Phase-2 L1 trigger's models that the configuration names
even in a Run 3 job. They are not in the default release:
`cms-data-reco_20_1` holds the 31 repositories at the versions cmsdist
builds the 20_1_X integration builds with ([pkgs/cms-data.json](../../pkgs/cms-data.json))
and the shower libraries a Run 2 simulation reads; this job's check
(`"data"` in [jobs.json](../jobs.json)) and the
`with-reco-data` dev shell use the release with it merged into the release
area (`cmssw_20_1-with-reco-data`,
[pkgs/cmssw-release.nix](../../pkgs/cmssw-release.nix)): the same build,
plus links.

So nothing else pays for the data: building the release, or any other
example, does not fetch it.
