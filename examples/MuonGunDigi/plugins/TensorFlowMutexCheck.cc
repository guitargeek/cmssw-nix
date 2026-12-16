// Checks that a thread which goes to sleep on one of TensorFlow's mutexes is
// woken again when the mutex is released.
//
// TensorFlow's libraries carry their own abseil, and the release has another
// one (flake.nix has the story). An abseil Mutex puts a thread to sleep and
// wakes it through four hooks, AbslInternalPerThreadSem{Init,Wait,Post,Poke},
// which are weak symbols so that a program can replace them. When the two
// copies had one name for them, the dynamic linker replaced them indeed: a
// thread that waited for TensorFlow's Mutex slept on the semaphore of the
// release's copy and was woken on that of TensorFlow's, which is to say
// never. On macOS a RECO job on four threads hung within its first hundred
// events; on Linux, with the hooks crossed on purpose, one hangs within ten,
// in the first network that two streams run at once.
//
// That needs two threads to want one mutex at the same moment, which the
// handful of events of a check does not give: the HLT job this module runs
// in, on four threads, never makes TensorFlow wait at all. So it is done
// here on purpose: one thread holds the mutex until another one sleeps on
// it.
//
// The mutex is the abseil one of TensorFlow's headers, the type behind
// tensorflow::mutex. Its lock() is in TensorFlow's library, and from there on
// the path is the one a session takes.

#include "FWCore/Framework/interface/MakerMacros.h"
#include "FWCore/Framework/interface/one/EDAnalyzer.h"
#include "FWCore/MessageLogger/interface/MessageLogger.h"
#include "FWCore/ParameterSet/interface/ConfigurationDescriptions.h"
#include "FWCore/ParameterSet/interface/ParameterSet.h"
#include "FWCore/ParameterSet/interface/ParameterSetDescription.h"
#include "FWCore/Utilities/interface/Exception.h"

#include "absl/base/options.h"
#include "absl/synchronization/mutex.h"

#include <chrono>
#include <future>
#include <memory>
#include <string_view>
#include <thread>

// The headers have to be TensorFlow's copy, which comes first on the include
// path of everything that uses TensorFlow (CMakeLists.txt). With the
// release's, whose namespace has a name of its own, this would test the
// wrong abseil and pass.
#define TFMUTEXCHECK_STRING_(x) #x
#define TFMUTEXCHECK_STRING(x) TFMUTEXCHECK_STRING_(x)
static_assert(std::string_view(TFMUTEXCHECK_STRING(ABSL_OPTION_INLINE_NAMESPACE_NAME)).find("cmssw") ==
                  std::string_view::npos,
              "absl/ is the release's abseil here, not the one of TensorFlow's headers");

class TensorFlowMutexCheck : public edm::one::EDAnalyzer<> {
public:
  explicit TensorFlowMutexCheck(edm::ParameterSet const& config)
      : hold_(config.getParameter<double>("hold")), patience_(config.getParameter<double>("patience")) {}

  static void fillDescriptions(edm::ConfigurationDescriptions& descriptions) {
    edm::ParameterSetDescription desc;
    desc.add<double>("hold", 0.2)->setComment("seconds the mutex is held after the other thread asked for it");
    desc.add<double>("patience", 30.)->setComment("seconds to wait for the other thread to get it");
    descriptions.addWithDefaultLabel(desc);
  }

  void beginJob() override;
  void analyze(edm::Event const&, edm::EventSetup const&) override {}

private:
  const double hold_;
  const double patience_;
};

void TensorFlowMutexCheck::beginJob() {
  // Shared, so that a waiter that never wakes can be left behind.
  struct State {
    absl::Mutex mutex;
    std::promise<void> asking;
    std::promise<void> got;
  };
  auto state = std::make_shared<State>();
  auto asking = state->asking.get_future();
  auto got = state->got.get_future();

  state->mutex.lock();
  std::thread waiter([state] {
    state->asking.set_value();
    // Taken: after a short spin the thread queues itself and sleeps on its
    // per-thread semaphore.
    state->mutex.lock();
    state->mutex.unlock();
    state->got.set_value();
  });
  asking.wait();
  std::this_thread::sleep_for(std::chrono::duration<double>(hold_));
  // Hands the mutex to the waiter and posts its semaphore.
  state->mutex.unlock();

  if (got.wait_for(std::chrono::duration<double>(patience_)) != std::future_status::ready) {
    waiter.detach();
    throw cms::Exception("TensorFlowMutexCheck")
        << "A thread that slept on a mutex of TensorFlow's abseil was not woken within " << patience_
        << " s of its release: TensorFlow's abseil and the release's share the hooks of the per-thread semaphore.";
  }
  waiter.join();
  edm::LogPrint("TensorFlowMutexCheck") << "TensorFlow's mutex: a thread that slept on it was woken";
}

DEFINE_FWK_MODULE(TensorFlowMutexCheck);
