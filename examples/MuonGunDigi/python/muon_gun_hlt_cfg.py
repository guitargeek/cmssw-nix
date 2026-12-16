# The High-Level Trigger: of the events the L1 trigger keeps, which does CMS
# record?
#
# The L1 trigger (python/muon_gun_l1_cfg.py) keeps about 100 000 bunch
# crossings a second, from coarse data in 4 us. The HLT is software - this
# same framework, on a farm of a few hundred nodes - that reconstructs each
# of those events in a few hundred milliseconds and keeps about one in a
# hundred. A trigger "path" is a sequence of reconstruction steps and
# filters, ordered so that the cheap ones reject first; the event is
# recorded if any path accepts it.
#
# This job runs one of them, HLT_Mu20 of the release's menu
# (HLTrigger/Configuration's HLT_GRun), with the menu's own modules:
#
#   L1TGlobalProducer      the L1 Global Trigger: evaluates the L1 menu's
#                          algorithms (L1_SingleMu18, ...) on the uGMT muons
#   HLTL1TSeed             the path's L1 seed: did L1_SingleMu18 fire?
#   HLTMuonL1TFilter       ... and which L1 muons fired it
#   MuonSeedGenerator      seeds from the DT segments, as offline
#   L2MuonSeedGenerator-   of those, the ones an accepted L1 muon points at
#     FromL1T
#   L2MuonProducer         the standalone ("L2") muon fit through the chambers
#   HLTMuonL2FromL1TPre-   an L2 muon from an accepted L1 muon (the menu's
#     Filter               pt cut here is 0: the cut is on the L3 muon)
#   HLTL3muonrecoSequence  the L3 muon: the tracker added, some fifty modules -
#                          the pixel and strip clusters unpacked from the raw
#                          data, the pixel tracks (alpaka, on the CPU), and
#                          three ways to a tracker track for each muon:
#                          outside-in from the L2 muon (seeded where a DNN
#                          says, TSGForOIDNN), inside-out from the pixel
#                          tracks near the L2 muon, and inside-out near the
#                          L1 muon; then the global fit with the chambers and
#                          a muon identification
#   HLTMuonL3PreFilter     an L3 muon above 20 GeV: the path's decision
#
# The L1 menu is the 2022 collisions menu, the newest in cms-data (later ones
# live in the conditions database); its L1_SingleMu18 is what the path seeds
# on.
#
# The HLT reads the detector as it is read out, as raw data, so this job
# first packs the simulated pixel and strip digis into FED buffers the way
# the detector does (the DIGI2RAW step of a production): the pixel cabling
# map that says which readout channel each pixel chip sits on is a synthetic
# one, written by plugins/PixelCablingMapWriter.cc, and so are the pixel
# gains the HLT calibrates the charge with (python/write_sim_conditions_cfg.py).
#
# plugins/HLTMuonMatch.cc then reads the filters' trigger objects back and
# matches them to the simulated muons.
#
# 20_1 only: the 10_6 configuration does not build the emulators and the HLT.
#
# Reads muon_gun_digi.root and sim_conditions.db, so run
# python/write_sim_conditions_cfg.py and python/muon_gun_digi_cfg.py first.
import os
import sys

import FWCore.ParameterSet.Config as cms

sys.path.insert(0, globals().get("__file__") and os.path.dirname(os.path.abspath(__file__))
                or os.path.join(os.getcwd(), "python"))
from muon_gun_stages import (add_calo_geometry, add_detinfo_fixups, add_l1_muon_emulation, add_muon_reco,
                              add_tracking_reco)

process = cms.Process("HLTX")

add_tracking_reco(process, False)
add_muon_reco(process, False)
add_detinfo_fixups(process, False)

# The HLT's fast propagators use a parabolic parametrisation of the field
# inside the tracker volume (ParabolicMf), which a job with the standard
# field configuration (Configuration.StandardSequences.MagneticField_cff)
# has next to the volume-based one. This job sets up the field by hand, so
# here it is, at the 3.8 T of the map the job reconstructs with (the
# standard configuration reads the magnet current from the run's
# conditions).
from MagneticField.ParametrizedEngine.ParabolicParametrizedField_cfi import (
    ParametrizedMagneticFieldProducer as _parabolicField,
)

process.ParabolicParametrizedMagneticFieldProducer = _parabolicField.clone(label="ParabolicMf")

# The alpaka modules (the pixel local reconstruction and tracking) on the
# backend this build has, the CPU.
process.load("Configuration.StandardSequences.Accelerators_cff")

# The DQM store, as every HLT menu and every production job has it. Nothing
# here books a histogram: it is here for the order it gives the process.
# Services are made first, so the DQM library, and with it the release's own
# protobuf and abseil, is loaded before the library of any module - before
# TensorFlow, which the outside-in seeding's DNN runs on and which carries
# a protobuf and an abseil of its own. In this order TensorFlow's libraries
# once bound their calls to the release's copies, and the first network of
# a job crashed (flake.nix has the story); without the store, in the other
# order, nothing showed.
process.load("DQMServices.Core.DQMStore_cfi")

# Four threads, and as many events in flight at once (streams), as an HLT
# node runs it. Two things only show that way. Modules that every stream has
# a copy of do for the first time, all at once, what one thread does once:
# on a RECO job that crashed the cut parser of GenParticlePruner, which is
# not thread-safe unless boost is told that it has to be (gen/CMakeLists.txt).
# And the streams share what a global module holds - here the session of the
# network that seeds the outside-in muons.
process.options.numberOfThreads = 4
process.options.numberOfStreams = 4

# --- raw data: the tracker as the detector reads it out ---------------------------
# The standard packers (the DIGI2RAW step of a production), and the event
# builder that assembles one FEDRawDataCollection out of them.
from EventFilter.SiPixelRawToDigi.SiPixelDigiToRaw_cfi import siPixelRawData
from EventFilter.SiStripRawToDigi.SiStripDigiToRaw_cfi import SiStripDigiToRaw

process.siPixelRawData = siPixelRawData.clone(UsePhase1=True)
process.siStripRawData = SiStripDigiToRaw.clone()
process.load("EventFilter.RawDataCollector.rawDataCollectorByLabel_cfi")
process.rawDataCollector.RawCollectionList = [cms.InputTag("siPixelRawData"), cms.InputTag("siStripRawData")]
process.rawData = cms.Sequence(process.siPixelRawData * process.siStripRawData * process.rawDataCollector)

# The pixel conditions the HLT reads on top of the offline ones, from
# python/write_sim_conditions_cfg.py: the gains its clustering calibrates
# the charge with, flat and for every phase-1 module; the generic errors
# (GenError) of the pixel templates, which its position estimates take
# their errors from, for the same two templates the FastSim job uses; and a
# second Lorentz angle, labelled forWidth, for the width of a cluster - the
# same payload, as the digitiser drifts the charge with one angle. (The
# cabling map the packer and the unpacker share is the one every job here
# reads, from the same file.)
process.pixelConditions.toGet += [
    cms.PSet(
        record=cms.string("SiPixelGainCalibrationForHLTRcd"),
        tag=cms.string("SiPixelGainCalibrationForHLT_flat"),
    ),
    cms.PSet(
        record=cms.string("SiPixelGenErrorDBObjectRcd"),
        tag=cms.string("SiPixelGenErrorDBObject_38T_2021"),
    ),
    cms.PSet(
        record=cms.string("SiPixelLorentzAngleRcd"),
        tag=cms.string("SiPixelLorentzAngle_ideal"),
        label=cms.untracked.string("forWidth"),
    ),
]

# --- L1: the muon trigger, then the Global Trigger -----------------------------
process.l1Emulation = add_l1_muon_emulation(process)

# The L1 menu: the algorithms, their conditions, and the prescale and mask
# tables, from the cms-data package L1Trigger-L1TGlobal.
process.load("L1Trigger.L1TGlobal.GlobalParameters_cff")
process.load("L1Trigger.L1TGlobal.TriggerMenu_cff")
process.TriggerMenu.L1TriggerMenuFile = "L1Menu_Collisions2022_v1_1_0.xml"
process.load("L1Trigger.L1TGlobal.PrescalesVetosFract_cff")

from L1Trigger.L1TGlobal.simGtStage2Digis_cfi import simGtStage2Digis

process.simGtStage2Digis = simGtStage2Digis.clone(
    MuonInputTag="simGmtStage2Digis",
    # the object map: which objects fired which algorithm, which the HLT
    # seed needs to hand the right muons on
    ProduceL1GtObjectMapRecord=cms.bool(True),
    # no muon showers are simulated
    useMuonShowers=cms.bool(False),
)


# --- HLT: modules taken from the menu -------------------------------------------
def take_from_menu(process, menu, labels):
    """Copy the named modules of the menu into the process, with the
    EventSetup components they name - propagators, fitters, hit builders -
    and the shared parameter sets they refer to (refToPSet_), and the ones
    those name, and so on. The menu itself is not loaded: it defines several
    hundred EventSetup components, many for packages or conditions this job
    does not have."""
    es = {}
    for name, comp in list(menu.es_producers_().items()) + list(menu.es_sources_().items()):
        es[name] = comp
        for key in ("ComponentName", "appendToDataLabel"):
            if hasattr(comp, key) and getattr(comp, key).value():
                es[getattr(comp, key).value()] = comp
    es.update(menu.psets_())

    def strings(pset):
        for name in pset.parameterNames_():
            value = getattr(pset, name)
            if isinstance(value, cms.PSet):
                yield from strings(value)
            elif isinstance(value, cms.VPSet):
                for p in value:
                    yield from strings(p)
            elif isinstance(value, cms.string):
                yield value.value()
            elif isinstance(value, cms.vstring):
                yield from value

    todo = []
    for label in labels:
        module = getattr(menu, label).clone()
        setattr(process, label, module)
        todo.append(module)
    taken = set()
    while todo:
        for s in strings(todo.pop()):
            comp = es.get(s)
            if comp is not None and comp.label_() not in taken and not hasattr(process, comp.label_()):
                taken.add(comp.label_())
                setattr(process, comp.label_(), comp.clone())
                todo.append(comp)


def module_labels(sequence):
    """The labels of the modules of a menu sequence, in order."""
    labels = []

    class Visitor:
        def enter(self, node):
            if isinstance(node, cms._Module) and node.label_() not in labels:
                labels.append(node.label_())

        def leave(self, node):
            pass

    sequence.visit(Visitor())
    return labels


from HLTrigger.Configuration.HLT_GRun_cff import fragment

hltL2Modules = [
    "hltL1sSingleMu18",
    "hltL1fL1sMu18L1Filtered0",
    "hltL2OfflineMuonSeeds",
    "hltL2MuonSeeds",
    "hltL2Muons",
    "hltL2MuonCandidates",
    "hltL2fL1sMu18L1f0L2Filtered10Q",
]
hltL3Modules = module_labels(fragment.HLTL3muonrecoSequence)
hltL3Filters = ["hltL1fForIterL3L1fL1sMu18L1Filtered0", "hltL3fL1sMu18L1f0L2f10QL3Filtered20Q"]
# EventSetup components no module names, found by their record: the pixel
# cabling, gains and position estimates in the form the alpaka modules read,
# and the maps from directions to detectors the muon identification
# associates its muons with the chambers through
hltRecordProducers = [
    "hltESPSiPixelCablingSoA",
    "hltESPSiPixelGainCalibrationForHLTSoA",
    "hltESPPixelCPEFastParamsPhase1",
] + [d + "DetIdAssociator" for d in ("calo", "ecal", "hcal", "ho", "muon", "preshower")]
take_from_menu(process, fragment, hltL2Modules + hltL3Modules + hltL3Filters + hltRecordProducers)

# DT only, as in the offline muon reconstruction: the gun fires into the
# barrel, and neither the CSC nor the RPC or GEM hits are reconstructed.
process.hltL2OfflineMuonSeeds.EnableCSCMeasurement = False
for _pset in (
    process.hltL2Muons.L2TrajBuilderParameters.FilterParameters,
    process.hltL2Muons.L2TrajBuilderParameters.BWFilterParameters,
):
    _pset.EnableCSCMeasurement = False
    _pset.EnableRPCMeasurement = False
    _pset.EnableGEMMeasurement = False

# The HLT's pixel clustering turns ADC counts into electrons through the
# gain payload and a conversion factor. The flat gain written for this job
# is 2 per ADC count, which the payload keeps as step 50 of the 253 it has
# between 0 and 10; the factor turns that back into the 135 electrons per
# ADC count the digitiser converted with.
for _name in ("VCaltoElectronGain", "VCaltoElectronGain_L1"):
    setattr(process.hltSiPixelClustersSoA, _name, 135.0 / (50 * 10.0 / 253))

# --- the muon chambers other than the DT ones -------------------------------------
# The gun fires into the barrel, and neither CSC, RPC nor GEM hits are
# simulated or reconstructed. The L3 muons' global fit and identification
# fetch their collections regardless, so they are produced empty
# (plugins/EmptyMuonCollectionProducers.cc), which is what their local
# reconstruction would produce here.
process.cscSegments = cms.EDProducer("EmptyCSCSegmentProducer")
process.rpcRecHits = cms.EDProducer("EmptyRPCRecHitProducer")
process.gemRecHits = cms.EDProducer("EmptyGEMRecHitProducer")
process.gemSegments = cms.EDProducer("EmptyGEMSegmentProducer")


# The RPC hits are fetched under two labels the configuration does not
# reach: MuonIdProducer's own is fixed in its code (rpcRecHits, as named
# above), and its timing's segment matcher falls back to hltRpcRecHits
# unless its parameters name one - which the menu's do not, so they do here.
def _name_rpc_hits(pset):
    for name in pset.parameterNames_():
        value = getattr(pset, name)
        if isinstance(value, cms.PSet):
            if hasattr(value, "TightMatchDT"):
                value.RPChits = cms.InputTag("rpcRecHits")
            _name_rpc_hits(value)


_name_rpc_hits(process.hltIterL3MuonsNoID)

# The calo-compatibility templates the identification names are two
# histogram files from cms-data (RecoMuon-MuonIdentification), which only the
# CmsDriverChain data carries. The menu does not fill the compatibility
# (fillCaloCompatibility = False), but a FileInPath resolves when the
# configuration is translated, whatever reads it, so the block goes - as in
# python/muon_gun_nano_cfg.py.
del process.hltIterL3MuonsNoID.MuonCaloCompatibility

# --- what the L3 muon identification needs besides ---------------------------------
# It associates each muon with the detectors it crossed: through the GEM
# chambers' geometry, which the reconstruction stages do not build (the DT,
# CSC and RPC ones they do), from the same detector description and without
# alignment; and through the calorimeters' geometry, whether or not it reads
# their hits (it does not here: useCalo, useEcal, useHcal are off).
from Geometry.GEMGeometryBuilder.gemGeometry_cfi import gemGeometry

process.gemGeometry = gemGeometry.clone(fromDDD=True, applyAlignment=False)
add_calo_geometry(process)

# --- the measurement ------------------------------------------------------------
# In an EndPath, so that it sees the events the path rejects as well.
process.hltMuons = cms.EDAnalyzer(
    "HLTMuonMatch",
    simTracks=cms.InputTag("g4SimHits"),
    l1Filter=cms.InputTag("hltL1fL1sMu18L1Filtered0"),
    l2Filter=cms.InputTag("hltL2fL1sMu18L1f0L2Filtered10Q"),
    l3Filter=cms.InputTag("hltL3fL1sMu18L1f0L2f10QL3Filtered20Q"),
    maxDeltaR=cms.double(0.3),
    # Well above the path's 20 GeV, so that neither the L1 pt resolution nor
    # the L3 one decides. Measured: 14/15 such muons at L1, 13/15 at L2, 14/15
    # at L3. The one L1 misses is the muon the L1 job misses, at eta -0.25 in
    # the gap between wheels 0 and -1, and the path cannot recover it: every
    # L3 muon has to come from an accepted L1 muon. The one L2 misses fired
    # L1, but the local reconstruction found a DT segment for it in one
    # station only (MB4 of wheel 2): the segment-based seeding makes no seed
    # from that, and the menu does not seed from an L1 muon alone
    # (UseUnassociatedL1 = False). L3 finds it all the same - that is what its
    # third iteration is for, inside-out from the pixel tracks around the L1
    # muon, without an L2 muon to start from.
    plateauPt=cms.double(25.0),
    minEfficiency=cms.double(0.8),
    # Measured: 1.008 at L2, from the muon chambers alone, and 0.999 at L3,
    # with the tracker.
    l2PtRatioRange=cms.vdouble(0.8, 1.25),
    l3PtRatioRange=cms.vdouble(0.97, 1.03),
)

# --- TensorFlow's mutex ---------------------------------------------------------
# A second check rides on this job, the one with a network in it and the DQM
# store before it: that a thread which goes to sleep on a mutex of
# TensorFlow's abseil is woken again (plugins/TensorFlowMutexCheck.cc). When
# it shared the hooks of its semaphore with the release's abseil, it was not,
# and a RECO job on four threads hung in the first network that two streams
# ran at once. The four streams here do not make TensorFlow wait even once,
# so the module does it on purpose, before the first event.
process.tensorFlowMutex = cms.EDAnalyzer("TensorFlowMutexCheck")

process.measurement = cms.EndPath(process.hltMuons + process.tensorFlowMutex)

process.hltL3 = cms.Sequence(sum((getattr(process, label) for label in hltL3Modules[1:]),
                                 getattr(process, hltL3Modules[0])))

# As in the menu, the L2 filter and the L1 filter of the L3 step are only
# run, not required (cms.ignore): the decision is the L3 filter's, which
# requires its L3 muon to come from an accepted L1 or L2 muon itself.
process.p = cms.Path(
    process.l1Emulation
    * process.simGtStage2Digis
    * process.offlineBeamSpot
    * process.hltL1sSingleMu18
    * process.hltL1fL1sMu18L1Filtered0
    * process.dt1DRecHits
    * process.dt4DSegments
    * process.hltL2OfflineMuonSeeds
    * process.hltL2MuonSeeds
    * process.hltL2Muons
    * process.hltL2MuonCandidates
    * cms.ignore(process.hltL2fL1sMu18L1f0L2Filtered10Q)
    * process.rawData
    * process.cscSegments
    * process.rpcRecHits
    * process.gemRecHits
    * process.gemSegments
    * process.hltL3
    * cms.ignore(process.hltL1fForIterL3L1fL1sMu18L1Filtered0)
    * process.hltL3fL1sMu18L1f0L2f10QL3Filtered20Q
)

# Online, the HLT unpacks everything from the raw data. Here the tracker is
# unpacked from the raw data packed above, but the muon chambers and the L1
# trigger are not: their inputs are the emulated L1 and the offline local
# reconstruction of the simulated digis, so those input tags are renamed (on
# the path: that is where the replacement looks).
from FWCore.ParameterSet.MassReplace import massReplaceInputTag

for old, new in [
    ("hltGtStage2Digis:Muon", "simGmtStage2Digis"),
    ("hltGtStage2Digis", "simGtStage2Digis"),
    ("hltGtStage2ObjectMap", "simGtStage2Digis"),
    ("hltDt4DSegments", "dt4DSegments"),
    ("hltCscSegments", "cscSegments"),
    ("hltRpcRecHits", "rpcRecHits"),
    ("hltGemRecHits", "gemRecHits"),
    ("hltGemSegments", "gemSegments"),
    ("hltOnlineBeamSpot", "offlineBeamSpot"),
]:
    massReplaceInputTag(process, old, new)
