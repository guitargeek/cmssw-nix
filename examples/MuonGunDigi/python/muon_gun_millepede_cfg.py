# The Millepede alignment, its first half: the tracks of
# python/muon_gun_tracks_cfg.py, written as the records pede fits.
#
# CMS aligns its tracker with Millepede II: the positions and orientations
# of all modules are fitted at once, to millions of tracks, as one linear
# least-squares problem. That comes in two steps.
#
#   mille   every track is fitted again, with General Broken Lines (the
#           multiple scattering in the material as kinks of the track), and
#           every hit is written down as what the big fit needs of it: the
#           residual, its uncertainty, and how it changes with the track's
#           own parameters and with the alignment parameters of the module
#           it is on. One record per track, in a binary file.
#   pede    a program of its own, which reads the records of all jobs and
#           solves for the alignment parameters.
#
# This job is the first step, for the muons of the gun: the tracking job
# with CMS's alignment producer behind its track fit, in the mode that
# writes the records (as the alignment group's jobs run it on the
# calibration streams),
#
#   muon_gun_mille.dat        the records
#   muon_gun_mille_tree.root  the modules, their positions and their labels
#
# and python/muon_gun_millepede_cfg_check.py reads the records back. There
# is nothing to align here - the detector is simulated and reconstructed in
# its ideal position, and twenty muons would not align it - but the records
# say whether the refit describes the hits. pede is not part of the flake.
#
# Only a release with Mille and General Broken Lines has the algorithm, which
# is the 20_1 one on Linux. On any other the job is the tracking job, and
# says so.
#
# Reads muon_gun_digi.root, so run python/muon_gun_digi_cfg.py first.
import glob
import os
import sys

import FWCore.ParameterSet.Config as cms

# the tracking is the job beside this file; cmsRun does not put the
# config's directory on sys.path
sys.path.insert(0, globals().get("__file__") and os.path.dirname(os.path.abspath(__file__))
                or os.path.join(os.getcwd(), "python"))
from muon_gun_tracks_cfg import process  # noqa: E402

has_millepede = bool(glob.glob(os.path.join(
    os.environ["CMSSW_BASE"], "lib", "pluginAlignmentMillePedeAlignmentAlgorithmPlugins.*")))

if has_millepede:
    # The alignment producer takes the tracks as trajectories, hit by hit.
    process.generalTracks.TrajectoryInEvent = True

    from Alignment.CommonAlignmentProducer.AlignmentProducerAsAnalyzer_cff import (  # noqa: E402
        AlignmentProducer as _alignmentProducer,
    )

    # That import has a side effect on this process: the file also imports
    # the muon geometries' database flavour, which is the DT geometry module
    # Python already has - the one of this job - switched to read the
    # chambers from the conditions database. Back to the detector
    # description.
    process.DTGeometryESModule.fromDDD = True

    process.AlignmentProducer = _alignmentProducer.clone(
        tjTkAssociationMapTag="generalTracks",
        # Without this the producer never hands the geometry to its
        # algorithm, which then crashes on the first track.
        enableAlignableUpdates=True,
    )
    # What is to be aligned: every module, as a rigid body - three shifts
    # and three rotations, 111111; without the shift along the strips where
    # the strips measure nothing along themselves.
    process.AlignmentProducer.ParameterBuilder.Selector.alignParams = [
        "TrackerP1PXBModule,111111",
        "TrackerP1PXECModule,111111",
        "TrackerTIBModuleUnit,101111",
        "TrackerTIDModuleUnit,111111",
        "TrackerTOBModuleUnit,101111",
        "TrackerTECModuleUnit,111111",
    ]
    _millepede = process.AlignmentProducer.algoConfig   # MillePedeAlignmentAlgorithm
    _millepede.mode = "mille"
    _millepede.binaryFile = "muon_gun_mille.dat"
    _millepede.treeFile = "muon_gun_mille_tree.root"
    # (the trees of an earlier run of this job are not overwritten: the
    # algorithm logs an error for each and leaves the file as it finds it)
    if os.path.exists("muon_gun_mille_tree.root"):
        os.remove("muon_gun_mille_tree.root")
    _millepede.monitorFile = ""
    _millepede.minNumHits = 8
    # the refit with General Broken Lines, as in the alignment group's setup
    _millepede.TrajectoryFactory.MaterialEffects = "LocalGBL"
    # (the global position of the tracker is not a condition that changes
    # in this job)
    _millepede.skipGlobalPositionRcdCheck = True

    # The producer starts from the alignment records, which this job has
    # none of: the tracker is where the detector description puts it.
    process.fakeAlignment = cms.ESSource(
        "FakeAlignmentSource",
        produceTracker=cms.bool(True),
        produceDT=cms.bool(False),
        produceCSC=cms.bool(False),
        produceGlobalPosition=cms.bool(True),
        produceTrackerSurfaceDeformation=cms.bool(True),
        appendToDataLabel=cms.string(""),
    )

    process.p += process.AlignmentProducer
else:
    print("muon_gun_millepede_cfg: this release has no Millepede alignment "
          "(no MillePedeAlignmentAlgorithm plugin): tracking only")
