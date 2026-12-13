# Z -> mumu from Herwig 7: the hard process, the angular-ordered parton
# shower, the cluster hadronisation and the decays, all Herwig's own, run
# inside cmsRun by GeneratorInterface/Herwig7Interface.
#
# A regression test for what the other two generator jobs here do not touch:
#   - the interface linked against the release's Herwig and ThePEG, and
#     Herwig reading its repository of defaults ($HERWIGPATH, which the
#     release's setup hook sets) and loading its modules at run time;
#   - ThePEG's LHAPDF interface finding Herwig's default PDF sets (CT14 LO
#     and NLO, which the dev shell provides).
# The settings are Herwig's defaults for LHC collisions (LHC.in), not a CMS
# tune: those ask for PDF sets the dev shell does not carry.
#
# Only a release with Herwig has the generator module, which is the 20_1 one
# on Linux. On any other the job says so and runs no event.
import os

import FWCore.ParameterSet.Config as cms

process = cms.Process("GEN")

process.load("FWCore.MessageService.MessageLogger_cfi")
process.MessageLogger.cerr.FwkReport.reportEvery = 100
process.source = cms.Source("EmptySource")

has_herwig = "HERWIGPATH" in os.environ

if not has_herwig:
    print("zmumu_herwig_cfg: this release has no Herwig 7 (HERWIGPATH is not set): no event generated")
    process.maxEvents = cms.untracked.PSet(input=cms.untracked.int32(0))
else:
    process.maxEvents = cms.untracked.PSet(input=cms.untracked.int32(200))

    process.RandomNumberGeneratorService = cms.Service(
        "RandomNumberGeneratorService",
        generator=cms.PSet(
            initialSeed=cms.untracked.uint32(12345),
            engineName=cms.untracked.string("HepJamesRandom"),
        ),
    )

    process.load("SimGeneral.HepPDTESSource.pythiapdt_cfi")

    # As the fragments of GeneratorInterface/Herwig7Interface write it: the
    # module puts the parameter sets named in parameterSets into a Herwig
    # input file (HerwigConfig.in), has Herwig read it into a run file
    # (<run>.run) and generates from that. Both are left in the working
    # directory, with Herwig's own report of the run (<run>-S<seed>.out).
    process.generator = cms.EDFilter(
        "Herwig7GeneratorFilter",
        run=cms.string("zmumu_herwig"),
        repository=cms.string("${HERWIGPATH}/HerwigDefaults.rpo"),
        dataLocation=cms.string("${HERWIGPATH:-6}"),
        generatorModule=cms.string("/Herwig/Generators/EventGenerator"),
        eventHandlers=cms.string("/Herwig/EventHandlers"),
        configFiles=cms.vstring(),
        crossSection=cms.untracked.double(-1),
        filterEfficiency=cms.untracked.double(1.0),
        pptomumu=cms.vstring(
            "read snippets/PPCollider.in",
            "cd /Herwig/Generators",
            "set EventGenerator:EventHandler:LuminosityFunction:Energy 13000.0",
            "cd /Herwig/MatrixElements",
            "insert SubProcess:MatrixElements[0] MEqq2gZ2ff",
            "set MEqq2gZ2ff:Process Muon",
            # the Z peak, as the Pythia jobs here cut it
            "set /Herwig/Cuts/MassCut:MinM 50.*GeV",
        ),
        # what CMS sets for every Herwig sample: particles that reach the
        # detector are the detector simulation's to decay
        stableParticles=cms.vstring(
            "set /Herwig/Decays/DecayHandler:MaxLifeTime 10*mm",
            "set /Herwig/Decays/DecayHandler:LifeTimeOption Average",
        ),
        parameterSets=cms.vstring("pptomumu", "stableParticles"),
    )

    from PhysicsTools.HepMCCandAlgos.genParticles_cfi import genParticles as _genParticles
    process.genParticles = _genParticles.clone(src=cms.InputTag("generator", "unsmeared"))

    # the same question as of the Pythia jobs: are these Z -> mumu events?
    process.checker = cms.EDAnalyzer(
        "GenZmumuChecker",
        genParticles=cms.InputTag("genParticles"),
        minZFraction=cms.double(0.75),
    )

    process.p = cms.Path(process.generator * process.genParticles * process.checker)
