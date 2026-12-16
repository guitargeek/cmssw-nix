# PYQUEN (quenched jets in heavy-ion collisions, on Pythia 6) twice in one
# job, from the release's own fragment and with two seeds, and a check that
# the two give different events (plugins/GenEventsDiffer.cc).
#
# A regression test for how the Fortran generators are linked. Pythia 6 is a
# static library, and CMSSW's interface to it replaces some of its routines,
# PYR among them: the random numbers, which CMSSW takes from the job's
# engine. PYQUEN's plugin links both, and which PYR it ends up with depends
# on the order of its link line and on whether the linker may drop a library
# it has not needed yet (--as-needed, which the plugin's BuildFile takes out
# of its flags for this reason; gen/cmssw_cmake.py). With Pythia's own PYR in
# the plugin the job ran as before - and every job generated the same events.
#
# Each generator runs in a helper process of its own (the fragment's
# ExternalGeneratorFilter), as two Fortran generators in one process would
# share their common blocks.
#
# Only a release with the Fortran generators has PYQUEN, which is the 20_1
# one on Linux. On any other the job says so and runs no event.
import os

import FWCore.ParameterSet.Config as cms

process = cms.Process("GEN")

process.load("FWCore.MessageService.MessageLogger_cfi")
process.source = cms.Source("EmptySource")

has_pyquen = os.path.exists(
    os.path.join(os.environ["CMSSW_BASE"], "lib", "pluginGeneratorInterfacePyquenInterfacePlugins.so")
)

if not has_pyquen:
    print("pyquen_seeds_cfg: this release has no PYQUEN (no Fortran generators): no event generated")
    process.maxEvents = cms.untracked.PSet(input=cms.untracked.int32(0))
else:
    process.maxEvents = cms.untracked.PSet(input=cms.untracked.int32(3))

    engine = cms.untracked.string("HepJamesRandom")
    process.RandomNumberGeneratorService = cms.Service(
        "RandomNumberGeneratorService",
        generator=cms.PSet(initialSeed=cms.untracked.uint32(12345), engineName=engine),
        generatorOtherSeed=cms.PSet(initialSeed=cms.untracked.uint32(67890), engineName=engine),
    )

    process.load("SimGeneral.HepPDTESSource.pythiapdt_cfi")

    from Configuration.Generator.Pyquen_GammaJet_pt20_2760GeV_cfi import generator

    process.generator = generator
    process.generatorOtherSeed = generator.clone()

    process.load("PhysicsTools.HepMCCandAlgos.genParticles_cfi")
    process.genParticles.src = cms.InputTag("generator", "unsmeared")
    process.genParticlesOtherSeed = process.genParticles.clone(src=cms.InputTag("generatorOtherSeed", "unsmeared"))

    process.differ = cms.EDAnalyzer(
        "GenEventsDiffer",
        first=cms.InputTag("genParticles"),
        second=cms.InputTag("genParticlesOtherSeed"),
    )

    process.p = cms.Path(
        process.generator
        * process.generatorOtherSeed
        * process.genParticles
        * process.genParticlesOtherSeed
        * process.differ
    )
