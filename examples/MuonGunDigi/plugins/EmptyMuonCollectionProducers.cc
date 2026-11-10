// Empty CSC segment, RPC rec-hit and GEM rec-hit and segment collections, and
// an empty list of CSC chambers that are off.
//
// The gun fires into |eta| < 0.8, which is the barrel: no muon in this
// example ever reaches a CSC chamber, no CSC or RPC digi is simulated, and no
// CSC or RPC local reconstruction runs. MuonIdProducer nevertheless asks for
// both collections for every muon it builds - the timing filler runs
// unconditionally and hands each muon to MuonSegmentMatcher, which fetches
// the segments before it has any way of knowing that the muon is in the
// barrel and that the answer will be empty.
//
// A missing product is an exception, an empty one is not, so these producers
// exist to make those fetches succeed with the honest answer. They are not
// stubs standing in for reconstruction that should be happening: with no CSC
// or RPC digis in the file, an empty collection is exactly what the local
// reconstruction would produce if it were run.
//
// The HLT job's L3 muons ask for the GEM ones too, for the same reasons: the
// global refit of an L3 muon fetches the GEM rec hits along with the other
// muon hits, and the HLT's muon identification matches its muons to the GEM
// segments as well as the DT and CSC ones. No GEM digis are simulated here
// either (the gun's muons never reach the endcap stations GEM sits in).
//
// The same identification maps directions to chambers through a muon
// detector-id associator, which reads the list of CSC chambers that are off
// (CSCBadChambersRcd) whatever it is configured to do with it. The release's
// source for that record reads a badchambers.dat from the working directory,
// and the standard one is an sqlite file of the conditions data; for a
// simulated detector the list is empty, so EmptyCSCBadChambers serves that.
#include "FWCore/Framework/interface/global/EDProducer.h"
#include "FWCore/Framework/interface/ESProducer.h"
#include "FWCore/Framework/interface/Event.h"
#include "FWCore/Framework/interface/EventSetupRecordIntervalFinder.h"
#include "FWCore/Framework/interface/MakerMacros.h"
#include "FWCore/Framework/interface/SourceFactory.h"
#include "FWCore/ParameterSet/interface/ParameterSet.h"

#include "CondFormats/CSCObjects/interface/CSCBadChambers.h"
#include "CondFormats/DataRecord/interface/CSCBadChambersRcd.h"

#include "DataFormats/CSCRecHit/interface/CSCSegmentCollection.h"
#include "DataFormats/GEMRecHit/interface/GEMRecHitCollection.h"
#include "DataFormats/GEMRecHit/interface/GEMSegmentCollection.h"
#include "DataFormats/RPCRecHit/interface/RPCRecHitCollection.h"

namespace {
  template <typename T>
  class EmptyCollectionProducer : public edm::global::EDProducer<> {
  public:
    explicit EmptyCollectionProducer(const edm::ParameterSet&) { this->template produces<T>(); }

    void produce(edm::StreamID, edm::Event& event, const edm::EventSetup&) const override {
      event.put(std::make_unique<T>());
    }
  };
}  // namespace

class EmptyCSCBadChambers : public edm::ESProducer, public edm::EventSetupRecordIntervalFinder {
public:
  explicit EmptyCSCBadChambers(const edm::ParameterSet&) {
    setWhatProduced(this);
    findingRecord<CSCBadChambersRcd>();
  }

  std::unique_ptr<CSCBadChambers> produce(const CSCBadChambersRcd&) { return std::make_unique<CSCBadChambers>(); }

protected:
  void setIntervalFor(const edm::eventsetup::EventSetupRecordKey&,
                      const edm::IOVSyncValue&,
                      edm::ValidityInterval& interval) override {
    interval = edm::ValidityInterval(edm::IOVSyncValue::beginOfTime(), edm::IOVSyncValue::endOfTime());
  }
};

typedef EmptyCollectionProducer<CSCSegmentCollection> EmptyCSCSegmentProducer;
typedef EmptyCollectionProducer<RPCRecHitCollection> EmptyRPCRecHitProducer;
typedef EmptyCollectionProducer<GEMRecHitCollection> EmptyGEMRecHitProducer;
typedef EmptyCollectionProducer<GEMSegmentCollection> EmptyGEMSegmentProducer;

DEFINE_FWK_MODULE(EmptyCSCSegmentProducer);
DEFINE_FWK_MODULE(EmptyRPCRecHitProducer);
DEFINE_FWK_MODULE(EmptyGEMRecHitProducer);
DEFINE_FWK_MODULE(EmptyGEMSegmentProducer);
DEFINE_FWK_EVENTSETUP_SOURCE(EmptyCSCBadChambers);
