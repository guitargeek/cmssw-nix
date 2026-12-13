# The event display: the muons of python/muon_gun_muons_cfg.py, for cmsShow.
#
# cmsShow (Fireworks) draws an event file against a geometry file in a format
# of its own, which a release writes with the FWRecoGeometry of
# Fireworks/Geometry. This job writes both from muon_gun_digi.root:
#
#   muon_gun_display.root   the standalone muon tracks, with the DT hits and
#                           segments they were fitted to
#   cmsRecoGeom-muongun.root  the tracker and the muon chambers as the
#                           reconstruction here sees them: the 2018 detector
#                           description the digis were made in, unaligned
#
# and python/muon_gun_display_cfg_check.py then has cmsShow draw the events,
# without a screen, into image files. To look at them yourself:
#
#   cmsShow -g cmsRecoGeom-muongun.root -c muon_gun_display.fwc muon_gun_display.root
#
# (the check writes muon_gun_display.fwc, the release's configuration for
# RECO files with these tracks in place of the tracker's).
#
# Only a release with the event display has the two geometry plugins and
# cmsShow, which is the 20_1 one on Linux (X11 and OpenGL). On any other
# the job reconstructs the muons and writes the events, and says that it
# stops there.
#
# Reads muon_gun_digi.root, so run python/muon_gun_digi_cfg.py first.
import os
import sys

import FWCore.ParameterSet.Config as cms

# the muon reconstruction is the job beside this file; cmsRun does not put
# the config's directory on sys.path
sys.path.insert(0, globals().get("__file__") and os.path.dirname(os.path.abspath(__file__))
                or os.path.join(os.getcwd(), "python"))
from muon_gun_muons_cfg import process  # noqa: E402

has_display = os.path.exists(os.path.join(os.environ["CMSSW_BASE"], "bin", "cmsShow.exe"))

process.out = cms.OutputModule(
    "PoolOutputModule",
    fileName=cms.untracked.string("muon_gun_display.root"),
    outputCommands=cms.untracked.vstring(
        "drop *",
        "keep recoTracks_standAloneMuons_*_*",
        "keep recoTrackExtras_standAloneMuons_*_*",
        "keep TrackingRecHitsOwned_standAloneMuons_*_*",
        "keep *_dt1DRecHits_*_*",
        "keep *_dt4DSegments_*_*",
        "keep *_offlineBeamSpot_*_*",
    ),
)
process.display = cms.EndPath(process.out)

if has_display:
    # The geometry cmsShow reads: every tracker module and muon chamber by
    # its DetId, with its shape and its place in the detector.
    process.FWRecoGeometryESProducer = cms.ESProducer(
        "FWRecoGeometryESProducer",
        Tracker=cms.untracked.bool(True),
        Muon=cms.untracked.bool(True),
        Calo=cms.untracked.bool(False),
        Timing=cms.untracked.bool(False),
    )
    process.dumpGeometry = cms.EDAnalyzer(
        "DumpFWRecoGeometry",
        level=cms.untracked.int32(1),
        tagInfo=cms.untracked.string("2018"),
        outputFileName=cms.untracked.string("cmsRecoGeom-muongun.root"),
    )
    process.display.insert(0, process.dumpGeometry)
else:
    print("muon_gun_display_cfg: this release has no event display (no cmsShow.exe): "
          "writing the events only")
