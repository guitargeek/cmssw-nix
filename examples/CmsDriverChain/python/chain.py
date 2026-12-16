"""A standard Run 3 MC production, as cmsDriver.py writes it.

Four steps, in the shape of the release validation's 2024 workflows, for a
single-muon sample (SingleMuPt10):

  1. GEN,SIM                                   -> step1.root
  2. DIGI,L1,DIGI2RAW,HLT (the 2024 menu)      -> step2.root
  3. RAW2DIGI,L1Reco,RECO,RECOSIM,PAT          -> step3.root, step3_inMINIAODSIM.root
  4. NANO                                      -> step4.root

`python3 chain.py <step>` writes step<step>_cfg.py for the full job, which
reads its conditions from the global tag over Frontier (see README.md);
`python3 chain.py --threads 4 <step>` writes it for four threads, as a
production runs it. offline() turns such a configuration into the job the
flake check runs.
"""
import subprocess
import sys

import FWCore.ParameterSet.Config as cms

COMMON = ["--conditions", "auto:phase1_2024_realistic", "--era", "Run3_2024",
          "--geometry", "DB:Extended", "--no_exec"]

# The Run 3 HF shower library is not on cms-data, nor in the release (which
# has Run 2's, and the Castor one, from cmsdist's tarballs; see flake.nix):
# switch the libraries off and point their file names, which must resolve
# even so, at a file that ships. HF (|eta| > 3) and Castor (|eta| > 5) fall
# back to the full simulation and the parameterised showers; a 10 GeV muon
# never gets there. See examples/MuonGunSim/README.md. (cmsDriver splits the
# commands at a backslash-n.)
NO_SHOWER_LIBRARIES = "\\n".join([
    "process.g4SimHits.HCalSD.UseShowerLibrary = False",
    "process.g4SimHits.CastorSD.useShowerLibrary = False",
    "process.g4SimHits.CastorShowerLibrary.FileName = cms.FileInPath('SimG4CMS/Calo/data/responsTBpim50.dat')",
    "process.HFLibraryFileBlock.FileName = cms.FileInPath('SimG4CMS/Calo/data/responsTBpim50.dat')",
])

STEPS = {
    1: ["SingleMuPt10_pythia8_cfi", "-s", "GEN,SIM", "-n", "10",
        "--beamspot", "DBrealistic", "--datatier", "GEN-SIM", "--eventcontent", "FEVTDEBUG",
        "--fileout", "file:step1.root", "--customise_commands", NO_SHOWER_LIBRARIES],
    2: ["step2", "-s", "DIGI:pdigi_valid,L1,DIGI2RAW,HLT:@relval2024", "-n", "-1",
        "--filein", "file:step1.root", "--datatier", "GEN-SIM-DIGI-RAW", "--eventcontent", "FEVTDEBUGHLT",
        "--fileout", "file:step2.root"],
    3: ["step3", "-s", "RAW2DIGI,L1Reco,RECO,RECOSIM,PAT", "-n", "-1",
        "--filein", "file:step2.root", "--datatier", "GEN-SIM-RECO,MINIAODSIM",
        "--eventcontent", "RECOSIM,MINIAODSIM", "--fileout", "file:step3.root"],
    4: ["step4", "-s", "NANO", "-n", "-1",
        "--filein", "file:step3_inMINIAODSIM.root", "--datatier", "NANOAODSIM", "--eventcontent", "NANOAODSIM",
        "--fileout", "file:step4.root"],
}


def generate(step, threads=1):
    """Run cmsDriver.py for one step; returns the configuration file name."""
    cfg = f"step{step}_cfg.py"
    parallel = ["--nThreads", str(threads)] if threads > 1 else []
    subprocess.run(["cmsDriver.py", *STEPS[step], *COMMON, *parallel, "--python_filename", cfg], check=True)
    return cfg


def offline(process):
    """The job without events and without the conditions database.

    Constructing the EventProcessor translates every parameter into its
    C++ ParameterSet (and resolves every FileInPath), constructs every
    scheduled module and every ES module, and runs beginJob: the missing
    plugins, data files and wrong parameters of the whole configuration.
    The conditions database is the one thing left out (no network in the
    build sandbox): the global tag, and the ES sources that read it on their
    own (the L1 muon trigger's l1ugmtdb connects to Frontier directly, and
    does so as it is constructed). With no event, no run begins and nothing
    asks for conditions.
    """
    process.source = cms.Source("EmptySource")
    process.maxEvents.input = 0
    del process.GlobalTag
    for label, source in list(process.es_sources_().items()):
        if source.type_() in ("PoolDBESSource", "CondDBESSource"):
            delattr(process, label)
    return process


if __name__ == "__main__":
    args = sys.argv[1:]
    threads = 1
    if args[:1] == ["--threads"]:
        threads = int(args[1])
        args = args[2:]
    for step in args:
        generate(int(step), threads)
