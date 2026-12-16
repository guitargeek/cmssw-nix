// Two generators that differ in nothing but their seed must not give the
// same events: fails the job on the first event that is the same in both
// collections, particle by particle.
//
// What it is here for (python/pyquen_seeds_cfg.py): a generator that is
// Fortran behind CMSSW's interface draws its random numbers through a
// routine CMSSW replaces - Pythia 6's PYR, which then asks the job's engine.
// Which PYR a process ends up with is decided by the dynamic loader, among
// all the libraries that define one. When PYQUEN's plugin carried Pythia's
// own, PYQUEN ran, and gave the same events whatever the seed.
#include "DataFormats/Common/interface/Handle.h"
#include "DataFormats/HepMCCandidate/interface/GenParticle.h"
#include "DataFormats/HepMCCandidate/interface/GenParticleFwd.h"
#include "FWCore/Framework/interface/Event.h"
#include "FWCore/Framework/interface/MakerMacros.h"
#include "FWCore/Framework/interface/one/EDAnalyzer.h"
#include "FWCore/MessageLogger/interface/MessageLogger.h"
#include "FWCore/ParameterSet/interface/ParameterSet.h"
#include "FWCore/Utilities/interface/EDGetToken.h"
#include "FWCore/Utilities/interface/Exception.h"
#include "FWCore/Utilities/interface/InputTag.h"

class GenEventsDiffer : public edm::one::EDAnalyzer<> {
public:
  explicit GenEventsDiffer(const edm::ParameterSet& ps)
      : first_(consumes<reco::GenParticleCollection>(ps.getParameter<edm::InputTag>("first"))),
        second_(consumes<reco::GenParticleCollection>(ps.getParameter<edm::InputTag>("second"))) {}

  void analyze(const edm::Event& event, const edm::EventSetup&) override {
    edm::Handle<reco::GenParticleCollection> first, second;
    event.getByToken(first_, first);
    event.getByToken(second_, second);
    if (first->empty() || second->empty())
      throw cms::Exception("GenEventsDiffer") << "An event without particles: " << first->size() << " and "
                                              << second->size() << ".";
    bool same = first->size() == second->size();
    for (size_t i = 0; same && i < first->size(); ++i) {
      const auto& a = (*first)[i];
      const auto& b = (*second)[i];
      same = a.pdgId() == b.pdgId() && a.status() == b.status() && a.px() == b.px() && a.py() == b.py() &&
             a.pz() == b.pz();
    }
    if (same)
      throw cms::Exception("GenEventsDiffer")
          << "Two generators with different seeds gave the same event, all " << first->size()
          << " particles of it: the generator does not draw its random numbers from the job's engine.";
    ++events_;
    particles_[0] += first->size();
    particles_[1] += second->size();
  }

  void endJob() override {
    if (events_ == 0)
      throw cms::Exception("GenEventsDiffer") << "No event to compare.";
    edm::LogPrint("GenEventsDiffer") << "GenEventsDiffer: " << events_ << " events, none the same for the two seeds ("
                                     << particles_[0] << " and " << particles_[1] << " particles)";
  }

private:
  const edm::EDGetTokenT<reco::GenParticleCollection> first_, second_;
  unsigned int events_ = 0;
  unsigned long particles_[2] = {0, 0};
};

DEFINE_FWK_MODULE(GenEventsDiffer);
