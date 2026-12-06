# Z -> mumu the way CMS fragments generate events today: a standard tune that
# takes its PDF from LHAPDF, and the generator run in a helper process
# (ExternalGeneratorFilter starts cmsExternalGenerator and trades events with
# it over shared memory).
#
# A regression test for two things nanogen_cfg.py does not touch, as it runs
# Pythia in-process with its internal PDF:
#   - Pythia 8 loading its LHAPDF plugin, libpythia8lhapdf6.so, at run time.
#     CUETP8M1 is Tune:pp 14 with Tune:preferLHAPDF = 2, so Pythia asks
#     LHAPDF for the NNPDF2.3 QCD+QED LO set; without the plugin it aborts
#     ("PDF initialization failed") and the job fails.
#   - cmsExternalGenerator being on PATH and able to run the generator.
# 20_1 only: 10_6 has no ExternalGeneratorFilter.
import FWCore.ParameterSet.Config as cms
from Configuration.Generator.Pythia8CommonSettings_cfi import pythia8CommonSettingsBlock
from Configuration.Generator.Pythia8CUEP8M1Settings_cfi import pythia8CUEP8M1SettingsBlock
from GeneratorInterface.Core.ExternalGeneratorFilter import ExternalGeneratorFilter

process = cms.Process("GEN")

process.load("FWCore.MessageService.MessageLogger_cfi")
process.MessageLogger.cerr.FwkReport.reportEvery = 100
process.source = cms.Source("EmptySource")
process.maxEvents = cms.untracked.PSet(input=cms.untracked.int32(200))

process.RandomNumberGeneratorService = cms.Service(
    "RandomNumberGeneratorService",
    generator=cms.PSet(
        initialSeed=cms.untracked.uint32(12345),
        engineName=cms.untracked.string("HepJamesRandom"),
    ),
)

# the particle data table; the helper process gets a copy of it
process.load("SimGeneral.HepPDTESSource.pythiapdt_cfi")

# as the shipped ..._ExtGen_cfi fragments write it
process.generator = ExternalGeneratorFilter(
    cms.EDFilter(
        "Pythia8GeneratorFilter",
        comEnergy=cms.double(13000.0),
        maxEventsToPrint=cms.untracked.int32(0),
        pythiaPylistVerbosity=cms.untracked.int32(0),
        pythiaHepMCVerbosity=cms.untracked.bool(False),
        filterEfficiency=cms.untracked.double(1.0),
        PythiaParameters=cms.PSet(
            pythia8CommonSettingsBlock,
            pythia8CUEP8M1SettingsBlock,
            processParameters=cms.vstring(
                "WeakSingleBoson:ffbar2gmZ = on",
                "23:onMode = off",
                "23:onIfAny = 13",
                "PhaseSpace:mHatMin = 50.",
            ),
            parameterSets=cms.vstring(
                "pythia8CommonSettings",
                "pythia8CUEP8M1Settings",
                "processParameters",
            ),
        ),
    ),
    _external_process_components_=cms.vstring("HepPDTESSource"),
)

from PhysicsTools.HepMCCandAlgos.genParticles_cfi import genParticles as _genParticles
process.genParticles = _genParticles.clone(src=cms.InputTag("generator", "unsmeared"))

# the events that come back from the helper process have to be the requested
# ones: Z -> mumu at the Z peak
process.checker = cms.EDAnalyzer(
    "GenZmumuChecker",
    genParticles=cms.InputTag("genParticles"),
    minZFraction=cms.double(0.75),
)

process.p = cms.Path(process.generator * process.genParticles * process.checker)
