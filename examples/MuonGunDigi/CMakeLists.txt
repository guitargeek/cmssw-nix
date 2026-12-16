cmake_minimum_required(VERSION 3.22)
set(EXAMPLE_NAME MuonGunDigi)
include(${CMAKE_CURRENT_LIST_DIR}/../cmake/ExampleSetup.cmake)

file(GLOB PLUGIN_FILES plugins/*.cc)
list(APPEND PLUGIN_FILES ${CMAKE_CURRENT_LIST_DIR}/../common/plugins/PixelLorentzAngleWriter.cc)

# PixelDetVOffWriter exists only because the 20_1
# SiPixelQualityESProducer consumes SiPixelDetVOffRcd unconditionally
# (see the file header). The 10_6 producer does not, so there is nothing
# for it to do there - and it uses PoolDBOutputService::writeOneIOV,
# which that era does not have.
#
# HcalSyntheticVMEMap serves the raw data jobs, which run on 20_1 only (the
# 10_6 configuration does not build the packers), and uses the ES token API
# that era does not have.
#
# L1MuonMatch and EmptyL1MuonInputs serve the L1 trigger job, also 20_1 only
# (the 10_6 configuration does not build the emulators), and so does
# TrackValidationCheck the validation job (nor the validation),
# DQMHistogramCheck the DQM job (nor the DQM modules), and HLTMuonMatch and
# TensorFlowMutexCheck the HLT job (nor the HLT, nor TensorFlow).
if($ENV{CMSSW_VERSION} MATCHES "CMSSW_10_")
  list(REMOVE_ITEM PLUGIN_FILES ${CMAKE_CURRENT_SOURCE_DIR}/plugins/PixelDetVOffWriter.cc)
  list(REMOVE_ITEM PLUGIN_FILES ${CMAKE_CURRENT_SOURCE_DIR}/plugins/HcalSyntheticVMEMap.cc)
  list(REMOVE_ITEM PLUGIN_FILES ${CMAKE_CURRENT_SOURCE_DIR}/plugins/L1MuonMatch.cc)
  list(REMOVE_ITEM PLUGIN_FILES ${CMAKE_CURRENT_SOURCE_DIR}/plugins/EmptyL1MuonInputs.cc)
  list(REMOVE_ITEM PLUGIN_FILES ${CMAKE_CURRENT_SOURCE_DIR}/plugins/TrackValidationCheck.cc)
  list(REMOVE_ITEM PLUGIN_FILES ${CMAKE_CURRENT_SOURCE_DIR}/plugins/DQMHistogramCheck.cc)
  list(REMOVE_ITEM PLUGIN_FILES ${CMAKE_CURRENT_SOURCE_DIR}/plugins/HLTMuonMatch.cc)
  list(REMOVE_ITEM PLUGIN_FILES ${CMAKE_CURRENT_SOURCE_DIR}/plugins/TensorFlowMutexCheck.cc)
endif()
add_library(MuonGunDigiTestPlugins SHARED ${PLUGIN_FILES})
set_target_properties(MuonGunDigiTestPlugins PROPERTIES PREFIX "plugin")

# The digi data formats and the SimHits they came from - the analyzer compares
# the two. It links neither Geant4 nor the digitisers themselves.
target_link_libraries(MuonGunDigiTestPlugins
  FWCoreFramework
  FWCoreServiceRegistry
  CondFormatsSiPixelObjects
  GeometryTrackerGeometryBuilder
  DataFormatsSiPixelDetId
  CondCoreDBOutputService
  # the empty HV-off map (plugins/PixelDetVOffWriter.cc, 20_1 only)
  CondFormatsSiStripObjects
  FWCoreMessageLogger
  FWCoreUtilities
  DataFormatsCommon
  DataFormatsSiPixelDigi
  DataFormatsSiStripDigi
  DataFormatsDetId
  DataFormatsTrackerCommon
  DataFormatsTrackerRecHit2D
  DataFormatsGeometryVector
  SimDataFormatsTrackingHit
  SimDataFormatsTrack
  DataFormatsTrackReco
  DataFormatsVertexReco
  SimDataFormatsVertex
  # the nanoAOD flat table over reco::Muon (plugins/RecoMuonFlatTableProducer.cc;
  # on 20_1 its SimpleFlatTableProducer.h names types through
  # Utilities/General's Demangle)
  DataFormatsMuonReco
  DataFormatsNanoAOD
  CommonToolsUtils
  UtilitiesGeneral
  # the empty CSC/RPC/GEM collections
  # (plugins/EmptyMuonCollectionProducers.cc)
  DataFormatsCSCRecHit
  DataFormatsRPCRecHit
  DataFormatsGEMRecHit
  # the calorimeter energy response (plugins/CaloEnergyResponse.cc)
  DataFormatsEcalRecHit
  DataFormatsHcalRecHit
  DataFormatsEcalDetId
  DataFormatsHcalDetId
  # the HCAL raw data round trip (plugins/HcalDigiRoundTrip.cc,
  # plugins/HcalSyntheticVMEMap.cc)
  DataFormatsHcalDigi
  CondFormatsHcalObjects
  GeometryCaloTopology
  SimDataFormatsCaloHit
  # nominal preshower conditions (plugins/PreshowerTrivialConditions.cc)
  CondFormatsESObjects
  CondFormatsDataRecord
  ROOT::Core
  ${TBB_LIBS}
)
# the L1 muon trigger job (plugins/L1MuonMatch.cc, plugins/EmptyL1MuonInputs.cc)
# the validation and DQM jobs (plugins/TrackValidationCheck.cc,
# plugins/DQMHistogramCheck.cc), and the HLT job (plugins/HLTMuonMatch.cc)
if(NOT $ENV{CMSSW_VERSION} MATCHES "CMSSW_10_")
  target_link_libraries(MuonGunDigiTestPlugins DataFormatsL1Trigger DataFormatsL1TMuon DataFormatsRPCDigi
    DQMServicesCore DataFormatsHLTReco DataFormatsRecoCandidate)
endif()
# TensorFlow's mutex (plugins/TensorFlowMutexCheck.cc). The headers of the
# release's TensorFlow come with the abseil it was built with, and that is the
# one the check is about: as for the release's own users of TensorFlow, an -I
# puts it before the abseil of the release, which the compiler wrapper names
# with -isystem. Only that one file sees it.
if(NOT $ENV{CMSSW_VERSION} MATCHES "CMSSW_10_")
  find_path(TENSORFLOW_INCLUDE_DIR NAMES tensorflow/core/public/session.h PATH_SUFFIXES tensorflow-cc REQUIRED)
  find_library(TENSORFLOW_FRAMEWORK NAMES tensorflow_framework REQUIRED)
  set_source_files_properties(plugins/TensorFlowMutexCheck.cc PROPERTIES
    INCLUDE_DIRECTORIES ${TENSORFLOW_INCLUDE_DIR})
  target_link_libraries(MuonGunDigiTestPlugins ${TENSORFLOW_FRAMEWORK})
endif()
