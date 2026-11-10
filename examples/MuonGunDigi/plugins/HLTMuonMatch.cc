// Which muons the gun fired does the HLT path keep, and which does it not?
//
// Every HLT filter that accepts an event stores the objects it accepted it
// for (a trigger::TriggerFilterObjectWithRefs): the L1 filter the L1 muons
// that fired the seed, the L2 filter the standalone muons above its
// threshold, the L3 filter the muons with the tracker added that pass the
// path's 20 GeV cut. Those objects are what physics analyses later match
// their own muons to, to know which of them fired the trigger.
//
// This does the same with the simulated muons. A muon well above the
// path's threshold has to be among the accepted objects of all three
// filters; one below it may or may not be, and is only counted - the
// trigger "turn-on" is where an efficiency study would look. For the
// matched muons, the bounds are on the median of pt(HLT)/pt(true) at L2 and
// at L3: the L2 fit uses the muon chambers alone, so it is coarse; the L3
// muon is measured by the tracker, and is what the cut is made on.
#include <algorithm>
#include <cmath>
#include <string>
#include <vector>

#include "DataFormats/HLTReco/interface/TriggerFilterObjectWithRefs.h"
#include "DataFormats/L1Trigger/interface/Muon.h"
#include "DataFormats/Math/interface/deltaR.h"
#include "DataFormats/RecoCandidate/interface/RecoChargedCandidate.h"
#include "FWCore/Framework/interface/Event.h"
#include "FWCore/Framework/interface/Frameworkfwd.h"
#include "FWCore/Framework/interface/MakerMacros.h"
#include "FWCore/Framework/interface/one/EDAnalyzer.h"
#include "FWCore/MessageLogger/interface/MessageLogger.h"
#include "FWCore/ParameterSet/interface/ParameterSet.h"
#include "FWCore/Utilities/interface/EDGetToken.h"
#include "FWCore/Utilities/interface/Exception.h"
#include "FWCore/Utilities/interface/InputTag.h"
#include "SimDataFormats/Track/interface/SimTrackContainer.h"

namespace {
  // The accepted muon of a filter closest to the simulated one, if any is
  // within maxDeltaR - by its direction at the vertex.
  template <typename P>
  const reco::RecoChargedCandidate* closest(const std::vector<reco::RecoChargedCandidateRef>& muons,
                                            const P& p,
                                            double maxDeltaR) {
    const reco::RecoChargedCandidate* best = nullptr;
    for (const auto& mu : muons) {
      const double dR = reco::deltaR(p.eta(), p.phi(), mu->eta(), mu->phi());
      if (dR < maxDeltaR) {
        maxDeltaR = dR;
        best = &*mu;
      }
    }
    return best;
  }

  double median(std::vector<double> v) {
    if (v.empty())
      return 0;
    auto mid = v.begin() + v.size() / 2;
    std::nth_element(v.begin(), mid, v.end());
    return *mid;
  }
}  // namespace

class HLTMuonMatch : public edm::one::EDAnalyzer<> {
public:
  explicit HLTMuonMatch(const edm::ParameterSet&);
  void analyze(const edm::Event&, const edm::EventSetup&) override;
  void endJob() override;

private:
  void checkRatio(const std::string& level, const std::vector<double>& ratios, const std::vector<double>& range) const;

  const edm::EDGetTokenT<edm::SimTrackContainer> simTracks_;
  const edm::EDGetTokenT<trigger::TriggerFilterObjectWithRefs> l1Filter_, l2Filter_, l3Filter_;
  const double maxDeltaR_;
  const double plateauPt_;
  const double minEfficiency_;
  const std::vector<double> l2PtRatioRange_, l3PtRatioRange_;

  unsigned events_ = 0, accepted_ = 0;
  unsigned plateau_ = 0, plateauL1_ = 0, plateauL2_ = 0, plateauL3_ = 0;
  unsigned below_ = 0, belowL3_ = 0;
  std::vector<double> l2PtRatios_, l3PtRatios_;
};

HLTMuonMatch::HLTMuonMatch(const edm::ParameterSet& ps)
    : simTracks_(consumes<edm::SimTrackContainer>(ps.getParameter<edm::InputTag>("simTracks"))),
      l1Filter_(consumes<trigger::TriggerFilterObjectWithRefs>(ps.getParameter<edm::InputTag>("l1Filter"))),
      l2Filter_(consumes<trigger::TriggerFilterObjectWithRefs>(ps.getParameter<edm::InputTag>("l2Filter"))),
      l3Filter_(consumes<trigger::TriggerFilterObjectWithRefs>(ps.getParameter<edm::InputTag>("l3Filter"))),
      maxDeltaR_(ps.getParameter<double>("maxDeltaR")),
      plateauPt_(ps.getParameter<double>("plateauPt")),
      minEfficiency_(ps.getParameter<double>("minEfficiency")),
      l2PtRatioRange_(ps.getParameter<std::vector<double>>("l2PtRatioRange")),
      l3PtRatioRange_(ps.getParameter<std::vector<double>>("l3PtRatioRange")) {
  if (l2PtRatioRange_.size() != 2 || l3PtRatioRange_.size() != 2)
    throw cms::Exception("Configuration") << "the pt ratio ranges are [min, max]";
}

void HLTMuonMatch::analyze(const edm::Event& event, const edm::EventSetup&) {
  ++events_;
  // A filter's product is there only if the path got as far as the filter;
  // it holds objects only if the filter accepted the event.
  std::vector<l1t::MuonRef> l1;
  std::vector<reco::RecoChargedCandidateRef> l2, l3;
  if (auto h = event.getHandle(l1Filter_); h.isValid())
    h->getObjects(trigger::TriggerL1Mu, l1);
  if (auto h = event.getHandle(l2Filter_); h.isValid())
    h->getObjects(trigger::TriggerMuon, l2);
  if (auto h = event.getHandle(l3Filter_); h.isValid())
    h->getObjects(trigger::TriggerMuon, l3);
  if (!l3.empty())
    ++accepted_;

  for (const auto& sim : event.get(simTracks_)) {
    // the gun's muons: primary (they have a generator particle), |pdg id| 13
    if (std::abs(sim.type()) != 13 || sim.noGenpart())
      continue;
    const auto& p = sim.momentum();
    // the L1 muon by the uGMT's extrapolation to the vertex
    const bool inL1 = std::any_of(l1.begin(), l1.end(), [&](const auto& mu) {
      return reco::deltaR(p.eta(), p.phi(), mu->etaAtVtx(), mu->phiAtVtx()) < maxDeltaR_;
    });
    const auto* inL2 = closest(l2, p, maxDeltaR_);
    const auto* inL3 = closest(l3, p, maxDeltaR_);
    edm::LogInfo("HLTMuonMatch") << "pt " << p.pt() << ", eta " << p.eta() << ": L1 " << (inL1 ? "yes" : "no")
                                 << ", L2 " << (inL2 ? inL2->pt() : 0.) << ", L3 " << (inL3 ? inL3->pt() : 0.);
    if (p.pt() >= plateauPt_) {
      ++plateau_;
      plateauL1_ += inL1;
      plateauL2_ += inL2 != nullptr;
      plateauL3_ += inL3 != nullptr;
      if (!inL3)
        edm::LogWarning("HLTMuonMatch") << "the muon with pt " << p.pt() << ", eta " << p.eta() << ", phi " << p.phi()
                                        << " did not pass the path (L1: " << (inL1 ? "yes" : "no")
                                        << ", L2: " << (inL2 ? "yes" : "no") << ")";
    } else {
      ++below_;
      belowL3_ += inL3 != nullptr;
    }
    if (inL2)
      l2PtRatios_.push_back(inL2->pt() / p.pt());
    if (inL3)
      l3PtRatios_.push_back(inL3->pt() / p.pt());
  }
}

void HLTMuonMatch::checkRatio(const std::string& level,
                              const std::vector<double>& ratios,
                              const std::vector<double>& range) const {
  const double m = median(ratios);
  if (m < range[0] || m > range[1])
    throw cms::Exception("HLTMuonMatch") << "median pt(" << level << ")/pt(true) " << m << " outside [" << range[0]
                                         << ", " << range[1] << "]";
}

void HLTMuonMatch::endJob() {
  if (plateau_ == 0)
    throw cms::Exception("HLTMuonMatch") << "no simulated muons above " << plateauPt_ << " GeV";
  const double efficiency = double(plateauL3_) / plateau_;
  edm::LogPrint("HLTMuonMatch") << "HLT: " << accepted_ << "/" << events_ << " events accepted; muons above "
                                << plateauPt_ << " GeV: " << plateauL1_ << "/" << plateau_ << " at L1, " << plateauL2_
                                << "/" << plateau_ << " at L2, " << plateauL3_ << "/" << plateau_
                                << " at L3; below: " << belowL3_ << "/" << below_
                                << " at L3; median pt(HLT)/pt(true) at L2 " << median(l2PtRatios_) << ", at L3 "
                                << median(l3PtRatios_);
  if (efficiency < minEfficiency_)
    throw cms::Exception("HLTMuonMatch") << "efficiency above " << plateauPt_ << " GeV " << efficiency << " below "
                                         << minEfficiency_;
  checkRatio("L2", l2PtRatios_, l2PtRatioRange_);
  checkRatio("L3", l3PtRatios_, l3PtRatioRange_);
}

DEFINE_FWK_MODULE(HLTMuonMatch);
