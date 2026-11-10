// Write the SiPixelFedCablingMap the jobs read: on 20_1 a synthetic phase-1
// map, for the raw data the HLT job packs and unpacks; on 10_6 an empty one,
// because the pixel digitiser insists on having one and never looks at it.
//
// The cabling map says where each pixel readout chip (ROC) sits in the
// readout: which FED, which of its links (fibers), which position on the
// link. The packer walks it to lay the digis out in FED buffers, the
// unpacker walks it back, and the alpaka unpacker of the HLT
// (SiPixelRawToClusterPhase1@alpaka) reads nothing but raw data.
//
// A real map cannot be built here. SiPixelFedCablingMapBuilder needs an
// ASCII module-to-link description, and the only ones in the release are
// phase-0 (three barrel layers, in CalibTracker/SiPixelConnectivity/test,
// which this build does not install). The phase-1 file the 2018 detector
// would need, pixelToLNK.ascii_phase1_v1, is named by the release's own
// writer configuration and is not shipped with it; the real map lives in the
// conditions database.
//
// So on 20_1 this builds one with the shape of the phase-1 readout: FEDs from
// 1200 (the first phase-1 pixel FED), up to 48 links per FED, up to 8 ROCs
// per link - the limits the alpaka unpacker is sized for - and each module's
// 16 ROCs on two links of its own, the modules in DetId order. That is not
// the detector's actual cabling (which spreads layer 1 over more links); it
// is a valid one, which is what a round trip through the raw format needs.
// What a ROC's position in its module means for the pixel coordinates is not
// in the map: PixelROC derives it from the DetId and the ROC's index in the
// module, the same way the packer and both unpackers do.
//
// The digitiser fetches the record unconditionally,
//
//   SiPixelDigitizerAlgorithm::initializeEvent: es.get<SiPixelFedCablingMapRcd>()
//
// and dereferences it only behind conditions that are off here (the bad FED
// channels with KillBadFEDChannels, and ROCs the quality payload marks bad,
// which the fake one never does), so the map it reads does not change what
// it simulates. On 10_6, which builds neither the packers nor the HLT, the map
// stays empty: it cannot be mistaken for a real cabling description.
#include <algorithm>
#include <memory>
#include <vector>

#include "CondCore/DBOutputService/interface/PoolDBOutputService.h"
#include "CondFormats/SiPixelObjects/interface/SiPixelFedCablingMap.h"
#include "FWCore/Framework/interface/Event.h"
#include "FWCore/Framework/interface/EventSetup.h"
#include "FWCore/Framework/interface/Frameworkfwd.h"
#include "FWCore/Framework/interface/MakerMacros.h"
#include "FWCore/Framework/interface/one/EDAnalyzer.h"
#include "FWCore/MessageLogger/interface/MessageLogger.h"
#include "FWCore/ParameterSet/interface/ParameterSet.h"
#include "FWCore/ServiceRegistry/interface/Service.h"
#include "FWCore/Utilities/interface/Exception.h"
#ifndef CMSSW_10_6_ERA
#include "CondFormats/SiPixelObjects/interface/PixelROC.h"
#include "CondFormats/SiPixelObjects/interface/SiPixelFedCablingTree.h"
#include "DataFormats/SiPixelDetId/interface/PixelSubdetector.h"
#include "Geometry/CommonTopologies/interface/PixelGeomDetUnit.h"
#include "Geometry/CommonTopologies/interface/PixelTopology.h"
#include "Geometry/Records/interface/TrackerDigiGeometryRecord.h"
#include "Geometry/TrackerGeometryBuilder/interface/TrackerGeometry.h"
#endif

class PixelCablingMapWriter : public edm::one::EDAnalyzer<> {
public:
  explicit PixelCablingMapWriter(const edm::ParameterSet& ps)
      : record_(ps.getParameter<std::string>("record")),
        version_(ps.getParameter<std::string>("version"))
#ifndef CMSSW_10_6_ERA
        ,
        geometryToken_(esConsumes())
#endif
  {
  }

  void analyze(const edm::Event&, [[maybe_unused]] const edm::EventSetup& es) override {
#ifndef CMSSW_10_6_ERA
    if (!payload_)
      payload_ = synthesize(es.getData(geometryToken_));
#endif
  }

  void endJob() override {
    edm::Service<cond::service::PoolDBOutputService> db;
    if (!db.isAvailable())
      throw cms::Exception("NoDBService") << "PoolDBOutputService is not configured";

#ifdef CMSSW_10_6_ERA
    SiPixelFedCablingMap payload(version_);
    if (db->isNewTagRequest(record_))
      db->createNewIOV<SiPixelFedCablingMap>(&payload, db->beginOfTime(), db->endOfTime(), record_);
    else
      db->appendSinceTime<SiPixelFedCablingMap>(&payload, db->currentTime(), record_);
    edm::LogWarning("PixelCablingMapWriter")
        << "wrote an empty SiPixelFedCablingMap (version '" << version_ << "') as " << record_;
#else
    if (!payload_)
      throw cms::Exception("NoEvent") << "PixelCablingMapWriter builds the map on the first event; there was none";
    // 20_1 collapsed createNewIOV/appendSinceTime into one call - the same
    // rename plugins/PixelLorentzAngleWriter.cc spells through this macro
    db->writeOneIOV(*payload_, db->beginOfTime(), record_);
    edm::LogWarning("PixelCablingMapWriter")
        << "wrote a synthetic SiPixelFedCablingMap (version '" << version_ << "') as " << record_ << ": "
        << payload_->det2PathMap().size() << " modules on FEDs " << payload_->fedIds().front() << "-"
        << payload_->fedIds().back();
#endif
  }

private:
#ifndef CMSSW_10_6_ERA
  std::unique_ptr<SiPixelFedCablingMap> synthesize(const TrackerGeometry& geometry) const {
    static constexpr unsigned int kFirstFed = 1200, kLastFed = 1349, kLinksPerFed = 48, kRocsPerLink = 8;

    std::vector<const PixelGeomDetUnit*> modules;
    for (const auto* det : geometry.detUnits()) {
      const unsigned int subdet = det->geographicalId().subdetId();
      if (subdet == PixelSubdetector::PixelBarrel || subdet == PixelSubdetector::PixelEndcap)
        modules.push_back(static_cast<const PixelGeomDetUnit*>(det));
    }
    std::sort(modules.begin(), modules.end(), [](const auto* a, const auto* b) {
      return a->geographicalId().rawId() < b->geographicalId().rawId();
    });

    SiPixelFedCablingTree tree(version_);
    unsigned int link = 0;  // over all FEDs
    for (const auto* module : modules) {
      const auto& topology = module->specificTopology();
      const int rocs = topology.rocsX() * topology.rocsY();
      for (int roc = 0; roc < rocs; ++roc) {
        const unsigned int fed = kFirstFed + (link + roc / kRocsPerLink) / kLinksPerFed;
        if (fed > kLastFed)
          throw cms::Exception("TooManyLinks") << "the pixel modules do not fit on FEDs " << kFirstFed << "-"
                                               << kLastFed;
        const unsigned int linkInFed = (link + roc / kRocsPerLink) % kLinksPerFed + 1;
        tree.addItem(fed, linkInFed, sipixelobjects::PixelROC(module->geographicalId().rawId(), roc, roc % kRocsPerLink + 1));
      }
      link += (rocs + kRocsPerLink - 1) / kRocsPerLink;
    }
    return std::make_unique<SiPixelFedCablingMap>(&tree);
  }
#endif

  const std::string record_;
  const std::string version_;
#ifndef CMSSW_10_6_ERA
  const edm::ESGetToken<TrackerGeometry, TrackerDigiGeometryRecord> geometryToken_;
  std::unique_ptr<SiPixelFedCablingMap> payload_;
#endif
};

DEFINE_FWK_MODULE(PixelCablingMapWriter);
