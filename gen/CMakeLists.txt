# 3.22 is what nixos-22.05 (used for the 10_6-era builds) ships
cmake_minimum_required(VERSION 3.22)
# macOS: compile against the SDK of the nix toolchain, never the host's.
# Left to itself, CMake asks xcrun for the system SDK; nixpkgs' cmake hook
# prevents that, but this project is configured by hand. The modern stdenv
# names its SDK in SDKROOT; the 22.05 one has none and wants an empty sysroot
# (its compiler wrapper supplies the headers), which is what its cmake hook
# passes. Building against the host SDK is not only impure: a library that
# records a recent SDK and has no LC_UUID - which the 22.05 linker never
# writes - is refused by dyld outright.
if(APPLE AND NOT DEFINED CMAKE_OSX_SYSROOT)
  set(CMAKE_OSX_SYSROOT "$ENV{SDKROOT}" CACHE PATH "macOS SDK (from SDKROOT, empty for the toolchain default)")
endif()
project(CMSSW LANGUAGES C CXX)

# C++ standard of the release era (20 for >= 13_X, 17 for the 10_6 era).
if(NOT DEFINED CMSSW_CXX_STANDARD)
  set(CMSSW_CXX_STANDARD 20)
endif()
set(CMAKE_CXX_STANDARD ${CMSSW_CXX_STANDARD})
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# macOS: keep the .so suffix for every library, the way ROOT itself does
# there. The name is baked into more places than the link line: the rootmaps
# genreflex writes (--rootmap-lib below), the library manifest the install
# step generates the cfi files from, and python's import of the pybind11
# modules, which only looks for .so.
#
# And allow undefined symbols at link time, which is the ELF default this
# build was written against. scram does not: it links every library with
# -Wl,-z,defs (-undefined,error on macOS; MISSING_SYMBOL_FLAGS in the
# project's BuildFile), in both eras, unless the BuildFile says
# NO_LIB_CHECKING. Here they are resolved when the library is loaded, and
# the plugin refresh at install time loads every plugin, so a symbol that is
# really missing still fails the build - just there rather than here. A
# symbol that is only missing from the library's own dependencies does not:
# by then some other library has brought it. How many of this build's links
# would pass scram's check has not been tried.
if(APPLE)
  set(CMAKE_SHARED_LIBRARY_SUFFIX ".so")
  set(CMAKE_SHARED_LINKER_FLAGS "${CMAKE_SHARED_LINKER_FLAGS} -undefined dynamic_lookup")
endif()

# Linux: a library depends on the libraries it uses, not on every one it is
# linked with - scram's --as-needed. The link line of a target is all that
# its BuildFile names and all that those name in turn, a hundred libraries
# for the median one, and without this each of them is recorded as needed:
# 256,386 entries in the release, of which some 35,000 are left. A job
# loaded what the packages of its modules could have used: 177 libraries for
# the median plugin, under a hundred now. Of the 1,209 plugin libraries, 180
# brought ONNX Runtime and 349 Geant4; 25 and 36 do.
#
# What goes with it: a library that is linked for another reason than a
# symbol the target refers to has to be named, with cmssw_keep(). Two are:
# one of TensorFlow's, which is linked for what it does when it is loaded,
# and fastjet's, which a library that does not name its own dependencies
# counts on. And a library that relied on what another one happened to load
# no longer finds it: SimG4Core/CustomPhysics and gsl, below.
#
# And a link that depends on the order of its libraries is not the same link
# any more: a shared library that is not needed where it stands is left out,
# with the symbols it would have given to what comes after it. That matters
# where a static library follows, and the BuildFiles that have this say so,
# with REM_LDFLAGS="-Wl,--as-needed": the plugins of PYQUEN and HYDJET, on
# Pythia 6 (gen/cmssw_cmake.py passes CMSSW_LINK_NO_AS_NEEDED to their link).
#
# The feature that keeps a library takes CMake 3.30 (LINK_LIBRARY, and that
# it wins over a plain mention of the same library); the toolchain of the
# 10_6 era has 3.22, and links as before - as scram did then, which took up
# --as-needed later.
set(CMSSW_LINK_AS_NEEDED OFF)
set(CMSSW_LINK_NO_AS_NEEDED "")
if(NOT APPLE AND CMAKE_VERSION VERSION_GREATER_EQUAL 3.30)
  set(CMSSW_LINK_AS_NEEDED ON)
  set(CMSSW_LINK_NO_AS_NEEDED -Wl,--no-as-needed)
  foreach(_kind SHARED MODULE EXE)
    set(CMAKE_${_kind}_LINKER_FLAGS "${CMAKE_${_kind}_LINKER_FLAGS} -Wl,--as-needed")
  endforeach()
  set(CMAKE_LINK_LIBRARY_USING_cmssw_keep_SUPPORTED TRUE)
  set(CMAKE_LINK_LIBRARY_USING_cmssw_keep
      "LINKER:--push-state,--no-as-needed" "<LINK_ITEM>" "LINKER:--pop-state")
  set(CMAKE_LINK_LIBRARY_cmssw_keep_ATTRIBUTES OVERRIDE=DEFAULT)
endif()
# cmssw_keep(<variable> <library>...): the libraries as an item for
# target_link_libraries that makes them dependencies of the target whether
# or not it uses a symbol of theirs.
function(cmssw_keep out)
  if(CMSSW_LINK_AS_NEEDED)
    list(JOIN ARGN "," _libraries)
    set(${out} "$<LINK_LIBRARY:cmssw_keep,${_libraries}>" PARENT_SCOPE)
  else()
    set(${out} ${ARGN} PARENT_SCOPE)
  endif()
endfunction()

# The release's version comes in as a cache entry (-DCMSSW_VERSION=...), but
# project(CMSSW) above has set a variable of the same name, the project's own
# version, to empty, and that hides it.
unset(CMSSW_VERSION)
if(NOT DEFINED CMSSW_VERSION)
  set(CMSSW_VERSION "CMSSW_UNKNOWN")
endif()

# ---------------------------------------------------------------------------
# Dependency management: all dependencies come from the nix build environment.
# The generated per-package CMakeLists reference scram tool names X through
# ${X_LIBRARIES} and ${X_INCLUDE_DIRECTORIES}, so define those here.
# ---------------------------------------------------------------------------

find_package(ROOT REQUIRED)
find_package(Boost REQUIRED COMPONENTS
  filesystem thread regex serialization program_options iostreams date_time chrono)
find_package(CLHEP REQUIRED)
find_package(Eigen3 REQUIRED NO_MODULE)
find_package(Python3 REQUIRED COMPONENTS Interpreter Development)
find_package(pybind11 REQUIRED)
find_package(tinyxml2 REQUIRED)
find_package(fmt REQUIRED)

# oneTBB ships a cmake config; classic TBB 2020 (10_6 era) does not.
find_package(TBB QUIET)
if(NOT TBB_FOUND)
  find_library(TBB_PLAIN_LIBRARY NAMES tbb REQUIRED)
endif()

find_library(md5_LIBRARIES NAMES cms-md5 REQUIRED)
find_path(md5_INCLUDE_DIRECTORIES NAMES edm_md5.h md5.h REQUIRED)
# libuuid is part of libSystem on macOS
if(APPLE)
  set(libuuid_LIBRARIES "")
else()
  find_library(libuuid_LIBRARIES NAMES uuid REQUIRED)
endif()
find_library(openssl_LIBRARIES NAMES crypto REQUIRED)
find_path(openssl_INCLUDE_DIRECTORIES NAMES openssl/md5.h REQUIRED)
find_library(zlib_LIBRARIES NAMES z REQUIRED)
find_library(jemalloc_LIBRARIES NAMES jemalloc REQUIRED)
if(CMSSW_WITH_CPU_FEATURES)
  find_library(cpu_features_LIBRARIES NAMES cpu_features REQUIRED)
  find_path(cpu_features_INCLUDE_DIRECTORIES NAMES cpu_features/cpu_features_macros.h REQUIRED)
endif()
if(CMSSW_WITH_ALPAKA)
  find_path(alpaka_INCLUDE_DIRECTORIES NAMES alpaka/alpaka.hpp REQUIRED)
endif()
if(CMSSW_WITH_XERCESC)
  find_library(xerces-c_LIBRARIES NAMES xerces-c REQUIRED)
  find_path(xerces-c_INCLUDE_DIRECTORIES NAMES xercesc/parsers/XercesDOMParser.hpp REQUIRED)
endif()
if(CMSSW_WITH_HEPMC)
  find_library(hepmc_LIBRARIES NAMES HepMC REQUIRED)
  find_path(hepmc_INCLUDE_DIRECTORIES NAMES HepMC/GenEvent.h REQUIRED)
  # The fortran-io half of HepMC 2 (IO_HEPEVT, the HEPEVT_Wrapper statics)
  # is a separate tool: libHepMCfio references the hepevt_ fortran common,
  # which the generator libraries define or link (Fortran's HepEvt.F, or
  # without Fortran the Pythia8Interface plugin's stand-in; gen/prepare
  # adds the tool to the users) - linking fio from every hepmc user would
  # make every one of them fail to dlopen.
  find_library(hepmcfio_LIBRARIES NAMES HepMCfio REQUIRED)
  set(hepmcfio_INCLUDE_DIRECTORIES ${hepmc_INCLUDE_DIRECTORIES})
  # scram tool names are case-insensitive; the GEM and ME0 validation
  # plugins spell this one "HepMC"
  set(HepMC_LIBRARIES ${hepmc_LIBRARIES})
  set(HepMC_INCLUDE_DIRECTORIES ${hepmc_INCLUDE_DIRECTORIES})
  # the same package (SimDataFormats/GeneratorProducts) also uses liblzma
  # through the scram tool name "xz"
  find_library(xz_LIBRARIES NAMES lzma REQUIRED)
  find_path(xz_INCLUDE_DIRECTORIES NAMES lzma.h REQUIRED)
endif()
# zstd: the streamer file format (IOPool/Streamer, and through it the DAQ
# input sources of EventFilter/Utilities)
if(CMSSW_WITH_ZSTD)
  find_library(zstd_LIBRARIES NAMES zstd REQUIRED)
  find_path(zstd_INCLUDE_DIRECTORIES NAMES zstd.h REQUIRED)
endif()
# lz4: the streamer file format's other compression (20_1)
if(CMSSW_WITH_LZ4)
  find_library(lz4_LIBRARIES NAMES lz4 REQUIRED)
  find_path(lz4_INCLUDE_DIRECTORIES NAMES lz4.h REQUIRED)
endif()
# openmp: PhysicsTools/XGBoost sets the OpenMP thread count around loading a
# model, so it needs omp.h and the runtime XGBoost itself uses - and, like
# scram's tool, not -fopenmp, which could load a second runtime. nixpkgs
# builds XGBoost with the stdenv compiler: on darwin clang, against LLVM's
# libomp (an external); with gcc, against gcc's own libgomp, whose omp.h is
# on gcc's built-in search path.
if(CMSSW_WITH_OPENMP)
  find_library(openmp_LIBRARIES NAMES omp REQUIRED)
  find_path(openmp_INCLUDE_DIRECTORIES NAMES omp.h REQUIRED)
elseif(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
  set(openmp_LIBRARIES gomp)
endif()
# xtd (header-only, passed in like alpaka's): -Dxtd_INCLUDE_DIRECTORIES
# CLUEstering (header-only, on alpaka; likewise): -Dcluestering_INCLUDE_DIRECTORIES
# bzip2 (scram tool bz2lib): the Geners archives of the JetMET correction
# tables
if(CMSSW_WITH_BZ2LIB)
  find_library(bz2lib_LIBRARIES NAMES bz2 REQUIRED)
  find_path(bz2lib_INCLUDE_DIRECTORIES NAMES bzlib.h REQUIRED)
endif()
if(CMSSW_WITH_VDT)
  # inline fast-math headers only (scram tool vdt_headers)
  find_path(vdt_headers_INCLUDE_DIRECTORIES NAMES vdt/vdtMath.h REQUIRED)
  # (scram tool vdt: the same headers and the library with the vectorised
  # array functions)
  set(vdt_INCLUDE_DIRECTORIES ${vdt_headers_INCLUDE_DIRECTORIES})
  find_library(vdt_LIBRARIES NAMES vdt REQUIRED)
endif()
if(CMSSW_WITH_GSL)
  find_library(gsl_LIBRARIES NAMES gsl REQUIRED)
  find_library(_gslcblas NAMES gslcblas REQUIRED)
  list(APPEND gsl_LIBRARIES ${_gslcblas})
  find_path(gsl_INCLUDE_DIRECTORIES NAMES gsl/gsl_math.h REQUIRED)
endif()
if(CMSSW_WITH_FASTJET)
  find_library(fastjet_LIBRARIES NAMES fastjet REQUIRED)
  foreach(_l fastjetplugins fastjettools siscone siscone_spherical)
    find_library(_fj_${_l} NAMES ${_l})
    if(_fj_${_l})
      list(APPEND fastjet_LIBRARIES ${_fj_${_l}})
    endif()
  endforeach()
  find_path(fastjet_INCLUDE_DIRECTORIES NAMES fastjet/PseudoJet.hh REQUIRED)
  # fastjet-contrib installs a single combined library, "fragile" by name:
  # it uses fastjet and fastjettools and names neither as a dependency, so
  # whoever links it has to bring them, used or not.
  find_library(fastjet-contrib_LIBRARIES NAMES fastjetcontribfragile REQUIRED)
  if(CMSSW_LINK_AS_NEEDED)
    find_library(_fj_fastjet NAMES fastjet REQUIRED)
    find_library(_fj_fastjettools NAMES fastjettools REQUIRED)
    cmssw_keep(_fj_kept ${_fj_fastjet} ${_fj_fastjettools})
    list(APPEND fastjet-contrib_LIBRARIES ${_fj_kept})
  endif()
  find_path(fastjet-contrib_INCLUDE_DIRECTORIES NAMES fastjet/contrib/SoftDrop.hh REQUIRED)
endif()
if(CMSSW_WITH_HEPPDT)
  find_library(heppdt_LIBRARIES NAMES HepPDT REQUIRED)
  find_library(_heppid NAMES HepPID REQUIRED)
  list(APPEND heppdt_LIBRARIES ${_heppid})
  find_path(heppdt_INCLUDE_DIRECTORIES NAMES HepPDT/ParticleID.hh REQUIRED)
  # PhysicsTools/RecoUtils spells the tool "HepPDT"
  set(HepPDT_LIBRARIES ${heppdt_LIBRARIES})
  set(HepPDT_INCLUDE_DIRECTORIES ${heppdt_INCLUDE_DIRECTORIES})
endif()
if(CMSSW_WITH_LWTNN)
  find_library(lwtnn_LIBRARIES NAMES lwtnn REQUIRED)
  find_path(lwtnn_INCLUDE_DIRECTORIES NAMES lwtnn/LightweightNeuralNetwork.hh REQUIRED)
endif()
if(CMSSW_WITH_OPENBLAS)
  find_library(openblas_LIBRARIES NAMES openblas REQUIRED)
endif()
if(CMSSW_WITH_HEPMC3)
  find_library(hepmc3_LIBRARIES NAMES HepMC3 REQUIRED)
  find_path(hepmc3_INCLUDE_DIRECTORIES NAMES HepMC3/GenEvent.h REQUIRED)
endif()
if(CMSSW_WITH_ONNXRUNTIME)
  find_library(onnxruntime_LIBRARIES NAMES onnxruntime REQUIRED)
  # CMSSW includes it as <onnxruntime/onnxruntime_cxx_api.h>
  find_path(onnxruntime_INCLUDE_DIRECTORIES NAMES onnxruntime/onnxruntime_cxx_api.h REQUIRED)
endif()
if(CMSSW_WITH_RIVET)
  # Rivet and YODA (nixpkgs), and tinyxml2: GeneratorInterface/RivetInterface,
  # whose particle-level producers NanoAOD's MC sequence schedules
  find_library(rivet_LIBRARIES NAMES Rivet REQUIRED)
  find_path(rivet_INCLUDE_DIRECTORIES NAMES Rivet/Rivet.hh REQUIRED)
  find_library(yoda_LIBRARIES NAMES YODA REQUIRED)
  find_path(yoda_INCLUDE_DIRECTORIES NAMES YODA/Histo.h REQUIRED)
  find_library(tinyxml2_LIBRARIES NAMES tinyxml2 REQUIRED)
  find_path(tinyxml2_INCLUDE_DIRECTORIES NAMES tinyxml2.h REQUIRED)
endif()
if(CMSSW_WITH_TAUOLAPP)
  # pkgs/tauolapp.nix; the libraries of cmsdist's tauolapp tool
  set(tauolapp_LIBRARIES "")
  foreach(l TauolaCxxInterface TauolaFortran TauolaTauSpinner TauolaHepMC TauolaHEPEVT)
    find_library(tauolapp_${l} NAMES ${l} REQUIRED)
    list(APPEND tauolapp_LIBRARIES ${tauolapp_${l}})
  endforeach()
  find_path(tauolapp_INCLUDE_DIRECTORIES NAMES Tauola/Tauola.h REQUIRED)
endif()
if(CMSSW_WITH_TENSORFLOW)
  # pkgs/tensorflow-cc.nix: the C++ libraries and headers of the binary wheel.
  # The headers directory also holds the Eigen, absl and protobuf versions
  # TensorFlow was built with, which its users must find before the build's
  # own: its Eigen is 3.5-dev (ml_dtypes needs it), the build's 3.4. (The
  # protobuf is the same 6.31.1 as the build's, see flake.nix.) As an -I,
  # it comes before the wrapper's -isystem directories; but then clang no
  # longer treats it as a
  # system header and reports what scram's -isystem hides: Eigen 3.5's
  # TensorMap narrows the size_t indices CMSSW passes to Index, an error by
  # default. Its users get that one turned off.
  find_library(tensorflow-cc_TF_CC NAMES tensorflow_cc REQUIRED)
  find_library(tensorflow-cc_TF_FRAMEWORK NAMES tensorflow_framework REQUIRED)
  add_library(tensorflow-cc INTERFACE)
  # Of the two libraries, the release references symbols of the framework
  # only (the session API is there). The other one has the kernels, the ops
  # and the session's implementation, which register themselves when it is
  # loaded: nothing refers to it, and it is needed all the same.
  cmssw_keep(_tf_cc ${tensorflow-cc_TF_CC})
  target_link_libraries(tensorflow-cc INTERFACE ${_tf_cc} ${tensorflow-cc_TF_FRAMEWORK})
  target_compile_options(tensorflow-cc INTERFACE -Wno-c++11-narrowing)
  set(tensorflow-cc_LIBRARIES tensorflow-cc)
  find_path(tensorflow-cc_INCLUDE_DIRECTORIES NAMES tensorflow/core/public/session.h
            PATH_SUFFIXES tensorflow-cc REQUIRED)
endif()
if(CMSSW_WITH_XGBOOST)
  find_library(xgboost_LIBRARIES NAMES xgboost REQUIRED)
  find_path(xgboost_INCLUDE_DIRECTORIES NAMES xgboost/c_api.h REQUIRED)
endif()
if(CMSSW_WITH_HLS)
  find_path(hls_INCLUDE_DIRECTORIES NAMES ap_int.h REQUIRED)
endif()
if(CMSSW_WITH_HLS4ML_EMULATOR_EXTRAS)
  find_library(hls4mlEmulatorExtras_LIBRARIES NAMES emulator_interface REQUIRED)
  find_path(hls4mlEmulatorExtras_INCLUDE_DIRECTORIES NAMES hls4ml/emulator.h REQUIRED)
  # The AXOL1TL (and CICADA) externals are the trained models, which
  # L1Trigger/L1TGlobal loads through the emulator interface at run time,
  # only for menus with those conditions: nothing to compile or link against.
  set(AXOL1TL_LIBRARIES "")
  set(CICADA_LIBRARIES "")
endif()
if(CMSSW_WITH_UTM)
  foreach(_l tmeventsetup tmtable tmxsd tmgrammar tmutil)
    find_library(_utm_${_l} NAMES ${_l} REQUIRED)
    list(APPEND utm_LIBRARIES ${_utm_${_l}})
  endforeach()
  find_path(utm_INCLUDE_DIRECTORIES NAMES tmEventSetup/tmEventSetup.hh REQUIRED)
endif()
if(CMSSW_WITH_CLASSLIB)
  find_library(classlib_LIBRARIES NAMES classlib REQUIRED)
  find_path(classlib_INCLUDE_DIRECTORIES NAMES classlib/iobase/Socket.h REQUIRED)
endif()
if(CMSSW_WITH_PROTOBUF)
  find_package(protobuf CONFIG REQUIRED)
  set(protobuf_LIBRARIES protobuf::libprotobuf)
  get_target_property(protobuf_INCLUDE_DIRECTORIES protobuf::libprotobuf
                      INTERFACE_INCLUDE_DIRECTORIES)
endif()
if(CMSSW_WITH_GEANT4)
  find_package(Geant4 REQUIRED)
  set(geant4core_LIBRARIES ${Geant4_LIBRARIES})
  set(geant4core_INCLUDE_DIRECTORIES ${Geant4_INCLUDE_DIRS})
  set(geant4_LIBRARIES ${Geant4_LIBRARIES})
  set(geant4_INCLUDE_DIRECTORIES ${Geant4_INCLUDE_DIRS})

  # Geant4_DEFINITIONS is not optional decoration: it carries
  # -DG4MULTITHREADED, -DG4_STORE_TRAJECTORY and -DG4VERBOSE, and the first
  # two change the layout of G4Event and G4TrackingManager. Code compiled
  # without them against a toolkit built with them links cleanly and then
  # reads the wrong offsets at run time. scram passes the same flags through
  # its geant4 toolfile. Applied globally, like the include directories
  # above, because the generated per-package targets have no place to hang
  # tool-specific definitions.
  # add_definitions, not add_compile_definitions: Geant4 ships these already
  # -D-prefixed, which is what the older command expects verbatim.

  # ... and Geant4_DEFINITIONS is still not all of them. -DG4USE_STD11 is
  # shipped in Geant4_CXX_FLAGS instead, mixed in among -Wall and -pedantic,
  # and it is every bit as load-bearing: tls.hh keys on it, so without it
  # G4ThreadLocal expands to __thread where the toolkit's own build used
  # thread_local. 238 installed headers declare variables with that macro -
  # G4TransportationManager::fTransportationManager among them - so leaving
  # it out means the toolkit and everything compiled against it disagree
  # about how those variables are declared. It surfaces as a compile error
  # only where the type has a non-trivial destructor, which __thread forbids:
  # SimG4Core/CustomPhysics has a G4ThreadLocal std::unique_ptr and is the
  # one place in the release that fails loudly rather than quietly.
  #
  # Take the -D options out of the flags variable and leave the rest: the
  # warning options and -std are CMSSW's own business, and -ftls-model is
  # deliberately not forced on CMSSW code (see gen/setup-hook.sh, which sizes
  # the static-TLS surplus for the toolkit alone).
  set(_g4_flag_definitions "")
  separate_arguments(_g4_cxx_flags NATIVE_COMMAND "${Geant4_CXX_FLAGS}")
  foreach(_flag IN LISTS _g4_cxx_flags)
    if(_flag MATCHES "^-D")
      list(APPEND _g4_flag_definitions "${_flag}")
    endif()
  endforeach()

  add_definitions(${Geant4_DEFINITIONS} ${_g4_flag_definitions})
  message(STATUS "Geant4: ${Geant4_VERSION}, definitions ${Geant4_DEFINITIONS} ${_g4_flag_definitions}")

  # scram's geant4 toolfile defines G4VERSION_NUMBER; CMake's Geant4Config
  # does not, and the CMSSW sources that test it do not include G4Version.hh
  # themselves. Undefined, `#if G4VERSION_NUMBER >= 1130` is `0 >= 1130` -
  # false, silently - so the 20_1-era guards all take their pre-11.3 branch:
  #
  #   RunManagerMT.cc / GeometryProducer.cc  RequestParallelOptimisation(false)
  #   FieldStepper.h / CMSTDormandPrince45.h  which Dormand-Prince stepper
  #
  # The first of those is not cosmetic. Without it Geant4 keeps parallel
  # geometry voxelisation on, and CMSSW's threading model - master finishes
  # initialisation and parks, then workers initialise - leaves the worker
  # sleeping in G4VoxelisationHelper::WaitForVoxelisationFinish for help that
  # is never coming. The job hangs after building the geometry, with no error.
  #
  # Read out of the installed header rather than computed from Geant4_VERSION,
  # so the number is whatever the toolkit itself says it is.
  find_file(_g4_version_header G4Version.hh PATHS ${Geant4_INCLUDE_DIRS}
            NO_DEFAULT_PATH REQUIRED)
  file(STRINGS "${_g4_version_header}" _g4_version_line
       REGEX "^[ \t]*#[ \t]*define[ \t]+G4VERSION_NUMBER[ \t]+[0-9]+")
  if(NOT _g4_version_line MATCHES "G4VERSION_NUMBER[ \t]+([0-9]+)")
    message(FATAL_ERROR "could not read G4VERSION_NUMBER from ${_g4_version_header}")
  endif()
  add_definitions(-DG4VERSION_NUMBER=${CMAKE_MATCH_1})
  message(STATUS "Geant4 version number: ${CMAKE_MATCH_1}")
endif()
if(CMSSW_WITH_HDF5)
  find_package(HDF5 REQUIRED COMPONENTS CXX)
  set(hdf5_LIBRARIES ${HDF5_LIBRARIES} ${HDF5_CXX_LIBRARIES})
  set(hdf5_INCLUDE_DIRECTORIES ${HDF5_INCLUDE_DIRS})
endif()
if(CMSSW_WITH_G4HEPEM)
  # SimG4Core/PhysicsLists asks for this as "g4hepemcore". Upstream splits the
  # implementation across four libraries and CMSSW's tracking manager pulls
  # symbols from all of them, so link the set rather than the front-end alone.
  foreach(_l g4HepEm g4HepEmData g4HepEmInit g4HepEmRun)
    find_library(_g4hepem_${_l} NAMES ${_l} REQUIRED)
    list(APPEND g4hepemcore_LIBRARIES ${_g4hepem_${_l}})
  endforeach()
  # PATH_SUFFIXES because the headers sit in include/G4HepEm/ while CMSSW
  # includes them unprefixed, so the subdirectory itself is the include path.
  find_path(g4hepemcore_INCLUDE_DIRECTORIES NAMES G4HepEmTrackingManager.hh
            PATH_SUFFIXES G4HepEm REQUIRED)
endif()
if(CMSSW_WITH_DD4HEP)
  # the 20_1-era geometry is built on DD4hep (DetectorDescription/DDCMS and
  # every Geometry/*Builder package)
  foreach(_l DDCore DDParsers DDRec)
    find_library(_dd4hep_${_l} NAMES ${_l} REQUIRED)
    list(APPEND dd4hep_LIBRARIES ${_dd4hep_${_l}})
  endforeach()
  find_path(dd4hep_INCLUDE_DIRECTORIES NAMES DD4hep/Detector.h REQUIRED)
  # SimG4Core/Geometry asks for dd4hep-geant4 by that name. Only the link
  # needs it: DDG4 installs its headers under the same prefix as DDCore, and
  # dd4hep_INCLUDE_DIRECTORIES is on the global include path already.
  find_library(dd4hep-geant4_LIBRARIES NAMES DDG4 REQUIRED)
  # ... and some packages ask for the core library alone
  find_library(dd4hep-core_LIBRARIES NAMES DDCore REQUIRED)
  # DD4hep counts lengths in mm or in cm, energies in MeV or in GeV: in
  # Geant4's units if it is built with DD4HEP_USE_GEANT4_UNITS, in ROOT's if
  # not. Its headers take their unit constants from the same macro, so what
  # is compiled against a DD4hep has to define it as that DD4hep was built
  # (scram's dd4hep-core tool does; cmsdist builds it for Geant4's units,
  # and so does pkgs/dd4hep.nix). Read from the installed configuration
  # rather than assumed: the two disagreeing is a geometry ten times too
  # small.
  get_filename_component(_dd4hep_prefix ${dd4hep_INCLUDE_DIRECTORIES} DIRECTORY)
  file(STRINGS ${_dd4hep_prefix}/cmake/DD4hepConfig.cmake _dd4hep_units
       REGEX "^set *\\( *DD4HEP_USE_GEANT4_UNITS +")
  if(NOT _dd4hep_units)
    message(FATAL_ERROR "${_dd4hep_prefix}/cmake/DD4hepConfig.cmake does not say which units DD4hep was built for")
  endif()
  if(_dd4hep_units MATCHES "ON")
    add_compile_definitions(DD4HEP_USE_GEANT4_UNITS=1)
    set(GENREFLEX_DD4HEP_DEFINITIONS -DDD4HEP_USE_GEANT4_UNITS=1)
  endif()
  message(STATUS "DD4hep: ${_dd4hep_units}")
endif()
if(CMSSW_WITH_CURL)
  find_library(curl_LIBRARIES NAMES curl REQUIRED)
  find_path(curl_INCLUDE_DIRECTORIES NAMES curl/curl.h REQUIRED)
endif()
if(CMSSW_WITH_PYTHIA8)
  find_library(pythia8_LIBRARIES NAMES pythia8 REQUIRED)
  find_path(pythia8_INCLUDE_DIRECTORIES NAMES Pythia8/Pythia.h REQUIRED)
endif()
if(CMSSW_WITH_LHAPDF)
  find_library(lhapdf_LIBRARIES NAMES LHAPDF REQUIRED)
  find_path(lhapdf_INCLUDE_DIRECTORIES NAMES LHAPDF/LHAPDF.h REQUIRED)
endif()
if(CMSSW_WITH_TAUOLAPP)
  # cmsdist's tauolapp tool uses hepmc, pythia8 and lhapdf: its users call
  # into them too (the TauSpinner table initialises its PDF through LHAPDF).
  # Without them the link still succeeds (-undefined dynamic_lookup), and the
  # call jumps to a null address in a job that loads no LHAPDF otherwise.
  list(APPEND tauolapp_LIBRARIES ${hepmc_LIBRARIES} ${pythia8_LIBRARIES} ${lhapdf_LIBRARIES})
  list(APPEND tauolapp_INCLUDE_DIRECTORIES ${hepmc_INCLUDE_DIRECTORIES} ${pythia8_INCLUDE_DIRECTORIES}
       ${lhapdf_INCLUDE_DIRECTORIES})
endif()
if(CMSSW_WITH_HIGHFIVE)
  # header-only; the HDF5 it wraps is the hdf5 tool
  find_path(highfive_INCLUDE_DIRECTORIES NAMES highfive/H5File.hpp REQUIRED)
  set(highfive_LIBRARIES ${hdf5_LIBRARIES})
endif()
if(CMSSW_WITH_SIGCPP)
  # libsigc++ 3 (20_1) or 2 (10_6), whichever the build has: headers under
  # include/sigc++-<abi>, and the generated sigc++config.h next to the
  # library
  find_library(sigcpp_LIBRARIES NAMES sigc-3.0 sigc-2.0 REQUIRED)
  string(REGEX REPLACE ".*sigc-([0-9.]+)\\.[a-z]+$" "\\1" _sigcpp_abi ${sigcpp_LIBRARIES})
  find_path(sigcpp_INCLUDE_DIRECTORIES NAMES sigc++/sigc++.h PATH_SUFFIXES sigc++-${_sigcpp_abi} REQUIRED)
  get_filename_component(_sigcpp_libdir ${sigcpp_LIBRARIES} DIRECTORY)
  list(APPEND sigcpp_INCLUDE_DIRECTORIES ${_sigcpp_libdir}/sigc++-${_sigcpp_abi}/include)
endif()
if(CMSSW_WITH_CORAL)
  # the CORAL libraries carry the lcg_ prefix (CoralKernel dlopens the
  # backend/service plugins under exactly that name)
  foreach(_c CoralBase CoralKernel CoralCommon RelationalAccess)
    find_library(${_c}_LIBRARIES NAMES lcg_${_c} REQUIRED)
    find_path(${_c}_INCLUDE_DIRECTORIES NAMES CoralBase/Exception.h REQUIRED)
  endforeach()
endif()

# ROOT: the scram tool names are fine-grained, but linking the common set of
# ROOT libraries everywhere is fine for our purposes.
set(_root_common_libs
  ROOT::Core ROOT::RIO ROOT::Net ROOT::Tree ROOT::TreePlayer ROOT::Thread
  ROOT::MathCore ROOT::MathMore ROOT::Hist ROOT::Matrix ROOT::Physics
  ROOT::GenVector ROOT::Smatrix ROOT::ROOTVecOps)
foreach(_t root rootcore rootcling rootrflx rootmath rootmathcore rootthread
        roothistmatrix rootsmatrix rootrio rootphysics)
  set(${_t}_LIBRARIES ${_root_common_libs})
  set(${_t}_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
endforeach()
# cmsdist's rootmath brings gsl, which MathMore is built on, and a package
# may count on that: SimG4Core/CustomPhysics integrates with gsl and names
# rootmath only.
if(CMSSW_WITH_GSL)
  list(APPEND rootmath_LIBRARIES ${gsl_LIBRARIES})
endif()
# TMVA on top of the common set (CommonTools/MVAUtils)
# RNTuple (the NanoAOD RNTuple output module), where ROOT has it
if(TARGET ROOT::ROOTNTuple)
  set(rootntuple_LIBRARIES ${_root_common_libs} ROOT::ROOTNTuple)
  set(rootntuple_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
endif()
# graphics pads (TopQuarkAnalysis/TopTools draws into a TCanvas)
set(rootgpad_LIBRARIES ${_root_common_libs} ROOT::Gpad)
set(rootgpad_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
# the graphics libraries as cmsdist's rootgraphics (Validation/RecoTau's
# DQMHistPlotter writes TPostScript files)
set(rootgraphics_LIBRARIES ${_root_common_libs} ROOT::Gpad ROOT::Graf ROOT::Graf3d ROOT::Postscript)
set(rootgraphics_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
# the histogram painter (CommonTools/TrackerMap) and the geometry library
# (DetectorDescription/DDCMS)
set(roothistpainter_LIBRARIES ${_root_common_libs} ROOT::HistPainter)
set(roothistpainter_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
set(rootgeom_LIBRARIES ${_root_common_libs} ROOT::Geom)
set(rootgeom_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
# TDatabasePDG (Validation/MuonGEMHits)
set(rooteg_LIBRARIES ${_root_common_libs} ROOT::EG)
set(rooteg_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
set(roottmva_LIBRARIES ${_root_common_libs} ROOT::TMVA)
set(roottmva_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
# Minuit/Minuit2 (Hcal method-2 pulse fits) and the TMultiLayerPerceptron
# (Ecal dead-channel recovery) on top of the common set
set(rootminuit_LIBRARIES ${_root_common_libs} ROOT::Minuit)
set(rootminuit_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
set(rootmlp_LIBRARIES ${_root_common_libs} ROOT::MLP)
set(rootmlp_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
# RooFit (PhysicsTools/Utilities)
set(roofit_LIBRARIES ${_root_common_libs} ROOT::RooFitCore ROOT::RooFit)
set(roofit_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
if(CMSSW_WITH_OPENGL)
  # What draws windows: the event display (Fireworks) and ECAL's
  # correlated-noise analysis. The tools of ROOT's GUI, OpenGL and Eve
  # libraries, each with the library cmsdist's tool of that name has (the
  # ROOT targets bring what those depend on), and OpenGL itself. Only in a
  # build with OpenGL, so that elsewhere a package that uses one of them
  # stops the configuration rather than build untried.
  set(rootrint_LIBRARIES ${_root_common_libs} ROOT::Rint)
  set(rootgui_LIBRARIES ${_root_common_libs} ROOT::Gui)
  # (as cmsdist's, rootinteractive comes with libpng and libjpeg: the event
  # display writes its views as images with them)
  find_library(_libpng NAMES png REQUIRED)
  find_library(_libjpeg NAMES jpeg REQUIRED)
  find_path(_png_include NAMES png.h REQUIRED)
  find_path(_jpeg_include NAMES jpeglib.h REQUIRED)
  set(rootinteractive_LIBRARIES ${_root_common_libs} ROOT::Gui ROOT::Rint ${_libpng} ${_libjpeg})
  set(rootinteractive_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS} ${_png_include} ${_jpeg_include})
  set(rootged_LIBRARIES ${_root_common_libs} ROOT::Ged)
  set(rootguihtml_LIBRARIES ${_root_common_libs} ROOT::GuiHtml)
  set(rootx11_LIBRARIES ${_root_common_libs} ROOT::GX11)
  set(rootrgl_LIBRARIES ${_root_common_libs} ROOT::RGL)
  set(rooteve_LIBRARIES ${_root_common_libs} ROOT::Eve)
  set(rootgeompainter_LIBRARIES ${_root_common_libs} ROOT::GeomPainter)
  set(rootgeomchecker_LIBRARIES ${_root_common_libs} ROOT::GeomChecker)
  foreach(_t rootrint rootgui rootged rootguihtml rootx11
          rootrgl rooteve rootgeompainter rootgeomchecker)
    set(${_t}_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
  endforeach()
  find_library(_libgl NAMES GL REQUIRED)
  find_library(_libglu NAMES GLU REQUIRED)
  find_path(opengl_INCLUDE_DIRECTORIES NAMES GL/glu.h REQUIRED)
  find_path(_gl_include NAMES GL/gl.h REQUIRED)
  list(APPEND opengl_INCLUDE_DIRECTORIES ${_gl_include})
  set(opengl_LIBRARIES ${_libgl} ${_libglu})
endif()
set(roofitcore_LIBRARIES ${_root_common_libs} ROOT::RooFitCore)
set(roofitcore_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
# Minuit2: from ROOT if it was built with it, else from the standalone
# Minuit2 package (pkgs/minuit2.nix, used with the 22.05-era ROOT)
if(TARGET ROOT::Minuit2)
  set(rootminuit2_LIBRARIES ${_root_common_libs} ROOT::Minuit2)
  set(rootminuit2_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS})
else()
  find_library(_minuit2_lib NAMES Minuit2 REQUIRED)
  find_library(_minuit2math_lib NAMES Minuit2Math REQUIRED)
  # the standalone package nests its header root at include/Minuit2
  find_path(_minuit2_inc NAMES Minuit2/Minuit2Minimizer.h PATH_SUFFIXES Minuit2 REQUIRED)
  set(rootminuit2_LIBRARIES ${_root_common_libs} ${_minuit2_lib} ${_minuit2math_lib})
  set(rootminuit2_INCLUDE_DIRECTORIES ${ROOT_INCLUDE_DIRS} ${_minuit2_inc})
endif()

set(boost_LIBRARIES Boost::filesystem Boost::thread Boost::regex
    Boost::serialization Boost::iostreams Boost::date_time)
set(boost_INCLUDE_DIRECTORIES ${Boost_INCLUDE_DIRS})
set(boost_header_INCLUDE_DIRECTORIES ${Boost_INCLUDE_DIRS})
set(boost_program_options_LIBRARIES Boost::program_options)
set(boost_program_options_INCLUDE_DIRECTORIES ${Boost_INCLUDE_DIRS})
set(boost_regex_LIBRARIES Boost::regex)
set(boost_serialization_LIBRARIES Boost::serialization)
set(boost_iostreams_LIBRARIES Boost::iostreams)
set(boost_chrono_LIBRARIES Boost::chrono)
set(boost_filesystem_LIBRARIES Boost::filesystem)
# header-only since boost 1.69
set(boost_system_LIBRARIES "")
set(boost_system_INCLUDE_DIRECTORIES ${Boost_INCLUDE_DIRS})

# nlohmann/json, header-only (20_1)
find_path(json_INCLUDE_DIRECTORIES NAMES nlohmann/json.hpp)
# conifer (header-only, passed in like xtd's: -Dconifer_INCLUDE_DIRECTORIES):
# conifer.h includes nlohmann/json, as cmsdist's tool uses json
if(conifer_INCLUDE_DIRECTORIES)
  list(APPEND conifer_INCLUDE_DIRECTORIES ${json_INCLUDE_DIRECTORIES})
endif()

# Fortran (20_1, on Linux): the generator interfaces with Fortran sources
# (AMPT, Hijing, the ReggeGribovPartonMC models, the beam halo, Pythia 6's
# glue, the classic jet matchers), and the common blocks CMSSW itself
# allocates (HEPEVT in SimDataFormats/GeneratorProducts, PYDATA in
# GeneratorInterface/Core). The flags of scram's gcc-f77compiler tool. The
# f77compiler tool is the runtime, for the C++ linker; without a Fortran
# compiler it is empty, and gen/prepare removes the Fortran sources.
if(CMSSW_WITH_FORTRAN)
  enable_language(Fortran)
  set(CMAKE_Fortran_FLAGS "${CMAKE_Fortran_FLAGS} -fno-second-underscore -O3 -std=legacy -Wno-unused-variable")
  find_library(f77compiler_LIBRARIES NAMES gfortran HINTS ${CMAKE_Fortran_IMPLICIT_LINK_DIRECTORIES} REQUIRED)
else()
  set(f77compiler_LIBRARIES "")
endif()

# Pythia 6 (scram's pythia6, pythia6_headers and pydata tools): static
# libraries, as cmsdist builds them, on LHAPDF; pydata is the PYDATA block
# data as an object file the users link in.
if(CMSSW_WITH_PYTHIA6)
  find_library(_pythia6 NAMES libpythia6.a pythia6 REQUIRED)
  find_library(_pythia6_dummy NAMES libpythia6_dummy.a pythia6_dummy REQUIRED)
  set(pythia6_LIBRARIES ${_pythia6} ${_pythia6_dummy} ${lhapdf_LIBRARIES} ${f77compiler_LIBRARIES})
  find_path(pythia6_headers_INCLUDE_DIRECTORIES NAMES general_pythia.inc REQUIRED)
  set(pythia6_INCLUDE_DIRECTORIES ${pythia6_headers_INCLUDE_DIRECTORIES})
  get_filename_component(_pythia6_libdir ${_pythia6} DIRECTORY)
  find_file(pydata_LIBRARIES NAMES pydata.o HINTS ${_pythia6_libdir} NO_DEFAULT_PATH REQUIRED)
endif()
# PYQUEN (jet quenching) and HYDJET++ (heavy-ion events) on Pythia 6
if(CMSSW_WITH_PYQUEN)
  find_library(_pyquen NAMES pyquen REQUIRED)
  set(pyquen_LIBRARIES ${_pyquen} ${pythia6_LIBRARIES})
endif()
if(CMSSW_WITH_HYDJET2)
  find_library(_hydjet2 NAMES hydjet2 REQUIRED)
  set(hydjet2_LIBRARIES ${_hydjet2} ${pyquen_LIBRARIES})
  find_path(hydjet2_INCLUDE_DIRECTORIES NAMES Hydjet2.h REQUIRED)
endif()

# The Millepede II alignment: Mille, the writer and reader of its binary
# files (scram's mille: the C++ library and its C interface), and the
# General Broken Lines track refit, which is built on it.
if(CMSSW_WITH_MILLE)
  find_library(_mille2 NAMES Mille2 REQUIRED)
  find_library(_millec NAMES MilleC REQUIRED)
  set(mille_LIBRARIES ${_mille2} ${_millec} ${zlib_LIBRARIES})
  find_path(mille_INCLUDE_DIRECTORIES NAMES Mille/MilleFactory.h REQUIRED)
endif()
if(CMSSW_WITH_GBL)
  find_library(_gbl NAMES GBL REQUIRED)
  set(gbl_LIBRARIES ${_gbl} ${mille_LIBRARIES})
  find_path(gbl_INCLUDE_DIRECTORIES NAMES GblTrajectory.h REQUIRED)
endif()

# Herwig 7 on ThePEG. Their libraries are in directories of their own
# (lib/ThePEG, lib/Herwig), from where ThePEG also loads its modules at run
# time. LesHouches.so and Herwig.so are two of those modules, linked for the
# classes the interface uses of them, as scram's tools have it.
if(CMSSW_WITH_THEPEG)
  find_library(_thepeg NAMES ThePEG PATH_SUFFIXES ThePEG REQUIRED)
  find_library(_thepeg_leshouches NAMES LesHouches.so PATH_SUFFIXES ThePEG REQUIRED)
  set(thepeg_LIBRARIES ${_thepeg} ${_thepeg_leshouches} ${lhapdf_LIBRARIES} ${gsl_LIBRARIES})
  find_path(thepeg_INCLUDE_DIRECTORIES NAMES ThePEG/Config/ThePEG.h REQUIRED)
endif()
if(CMSSW_WITH_HERWIG7)
  find_library(_herwig_api NAMES HerwigAPI PATH_SUFFIXES Herwig REQUIRED)
  find_library(_herwig NAMES Herwig.so PATH_SUFFIXES Herwig REQUIRED)
  set(herwig7_LIBRARIES ${_herwig_api} ${_herwig} ${thepeg_LIBRARIES})
  find_path(herwig7_INCLUDE_DIRECTORIES NAMES Herwig/API/HerwigAPI.h REQUIRED)
endif()

# sockets: scram's system libraries for sockets and dynamic loading (crypt,
# dl, rt), of which PerfTools uses dlsym. Empty where that is in the C
# library itself.
set(sockets_LIBRARIES "${CMAKE_DL_LIBS}")

# Remote storage, FWStorage's adaptors (20_1). XRootD with its private
# headers, which the adaptor includes (XrdCl internals), as scram's tool.
if(CMSSW_WITH_XROOTD)
  find_library(_xrdutils NAMES XrdUtils REQUIRED)
  find_library(_xrdcl NAMES XrdCl REQUIRED)
  set(xrootd_LIBRARIES ${_xrdutils} ${_xrdcl})
  find_path(_xrootd_include NAMES XrdCl/XrdClFile.hh PATH_SUFFIXES xrootd REQUIRED)
  set(xrootd_INCLUDE_DIRECTORIES ${_xrootd_include} ${_xrootd_include}/private)
endif()
if(CMSSW_WITH_DAVIX)
  find_library(davix_LIBRARIES NAMES davix REQUIRED)
  find_path(davix_INCLUDE_DIRECTORIES NAMES davix.hpp PATH_SUFFIXES davix REQUIRED)
endif()
if(CMSSW_WITH_DCAP)
  # libdcap exports dc_errno only as the thread-safe accessor, which dcap.h
  # declares under _REENTRANT: gcc's -pthread defines it, and scram compiles
  # everything with -pthread. This build does not, so the dcap users get it
  # from the tool, as an interface target's definition.
  find_library(_dcap_library NAMES dcap REQUIRED)
  add_library(cmssw_dcap INTERFACE IMPORTED)
  set_target_properties(cmssw_dcap PROPERTIES
    INTERFACE_LINK_LIBRARIES ${_dcap_library}
    INTERFACE_COMPILE_DEFINITIONS _REENTRANT)
  set(dcap_LIBRARIES cmssw_dcap)
  find_path(dcap_INCLUDE_DIRECTORIES NAMES dcap.h REQUIRED)
endif()
# FFTJet and the (double precision) FFTW it runs on: RecoJets (20_1)
if(CMSSW_WITH_FFTW3)
  find_library(fftw3_LIBRARIES NAMES fftw3 REQUIRED)
  find_path(fftw3_INCLUDE_DIRECTORIES NAMES fftw3.h REQUIRED)
endif()
if(CMSSW_WITH_FFTJET)
  find_library(fftjet_LIBRARIES NAMES fftjet REQUIRED)
  find_path(fftjet_INCLUDE_DIRECTORIES NAMES fftjet/Grid2d.hh REQUIRED)
endif()
# the Run 2 PPS proton transport (20_1)
if(CMSSW_WITH_HECTOR)
  find_library(hector_LIBRARIES NAMES Hector REQUIRED)
  find_path(hector_INCLUDE_DIRECTORIES NAMES H_BeamLine.h REQUIRED)
endif()
# HeterogeneousCore's MPI accelerator (20_1)
if(CMSSW_WITH_MPI)
  find_library(mpi_LIBRARIES NAMES mpi REQUIRED)
  find_path(mpi_INCLUDE_DIRECTORIES NAMES mpi.h REQUIRED)
endif()
# PerfTools' profilers (20_1): valgrind's client requests (header-only) and
# the Perfetto tracing SDK
if(CMSSW_WITH_VALGRIND)
  find_path(valgrind_INCLUDE_DIRECTORIES NAMES valgrind/callgrind.h REQUIRED)
endif()
if(CMSSW_WITH_PERFETTO)
  find_library(perfetto_LIBRARIES NAMES perfetto REQUIRED)
  find_path(perfetto_INCLUDE_DIRECTORIES NAMES perfetto.h REQUIRED)
endif()

# scram's flag tools: compile options for the targets that <use> them, and
# not for their dependents (NO_RECURSIVE_EXPORT), as cmsdist defines them in
# scram-tools.file/tools/gcc/*-flag.xml. The generator adds <tool>_FLAGS to
# the private compile options of such a target.
set(ofast-flag_FLAGS -Ofast -fno-reciprocal-math)
if(CMAKE_SYSTEM_PROCESSOR MATCHES "x86_64|AMD64|ppc64le")
  list(APPEND ofast-flag_FLAGS -mrecip=none)
endif()
set(no-array-bounds-flag_FLAGS -Wno-error=array-bounds -Wno-array-bounds)

if(TBB_FOUND)
  set(tbb_LIBRARIES TBB::tbb)
else()
  set(tbb_LIBRARIES ${TBB_PLAIN_LIBRARY})
endif()
find_path(tbb_INCLUDE_DIRECTORIES NAMES oneapi/tbb.h tbb/tbb.h REQUIRED)

set(clhep_LIBRARIES CLHEP::CLHEP)
set(clhep_INCLUDE_DIRECTORIES ${CLHEP_INCLUDE_DIRS})
set(clhepheader_INCLUDE_DIRECTORIES ${CLHEP_INCLUDE_DIRS})

set(eigen_LIBRARIES Eigen3::Eigen)
set(eigen_INCLUDE_DIRECTORIES ${EIGEN3_INCLUDE_DIRS})

set(python3_LIBRARIES Python3::Python)
set(python3_INCLUDE_DIRECTORIES ${Python3_INCLUDE_DIRS})
set(py3-pybind11_LIBRARIES pybind11::headers Python3::Python)
set(py3-pybind11_INCLUDE_DIRECTORIES ${pybind11_INCLUDE_DIRS} ${Python3_INCLUDE_DIRS})
# Boost.Python, where the build has the library (-Dboost_python_LIBRARY, of
# the boost found above built with this python): CondCore/CondDB's wrapper
# module
if(boost_python_LIBRARY)
  set(boost_python_LIBRARIES ${boost_python_LIBRARY} Python3::Python)
  set(boost_python_INCLUDE_DIRECTORIES ${Boost_INCLUDE_DIRS} ${Python3_INCLUDE_DIRS})
endif()
# The 10_6-era tool names ("python" was python2 back then; we build the
# python3 variant of the release, which existed as cmsRunPython3).
set(python_LIBRARIES Python3::Python)
set(python_INCLUDE_DIRECTORIES ${Python3_INCLUDE_DIRS})
set(py2-pybind11_LIBRARIES pybind11::headers Python3::Python)
set(py2-pybind11_INCLUDE_DIRECTORIES ${pybind11_INCLUDE_DIRS} ${Python3_INCLUDE_DIRS})

# tinyxml2 < 7 (10_6 era) exports the target without namespace
if(TARGET tinyxml2::tinyxml2)
  set(tinyxml2_LIBRARIES tinyxml2::tinyxml2)
else()
  set(tinyxml2_LIBRARIES tinyxml2)
endif()
find_path(tinyxml2_INCLUDE_DIRECTORIES NAMES tinyxml2.h REQUIRED)

set(fmt_LIBRARIES fmt::fmt)
find_path(fmt_INCLUDE_DIRECTORIES NAMES fmt/format.h REQUIRED)

# libatomic and librt are glibc/gcc things; on macOS their contents are in
# libSystem and the compiler runtime
if(APPLE)
  set(gcc-atomic_LIBRARIES "")
  set(rt_LIBRARIES "")
else()
  set(gcc-atomic_LIBRARIES atomic)
  set(rt_LIBRARIES rt)
endif()
# (scram's resolv tool is FORCE_LINK, as tensorflow-cc is: linked whether or
# not a symbol of it is used)
cmssw_keep(resolv_LIBRARIES resolv)

# ---------------------------------------------------------------------------
# Global compile flags
# ---------------------------------------------------------------------------

# what scram's microarch flags would name the default target
if(CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|AMD64)$")
  set(_cms_micro_arch "x86-64")
else()
  set(_cms_micro_arch "armv8.0-a")
endif()

# The project macros as scram defines them for everything compiled in a
# CMSSW area, as string literals: the release version recorded in the
# process history is the stringified PROJECT_VERSION, quotes included.
# CMSSW_GIT_HASH: the Phase-2 L1 trigger code tells a CMSSW build from its
# standalone (HLS) emulation by it, down to the data members of the
# L1TCalorimeterPhase2 GCT clusters. genreflex gets it too (below), so that
# the dictionaries describe the same classes.
add_compile_definitions(
  GNU_GCC
  _GNU_SOURCE
  TBB_SUPPRESS_DEPRECATED_MESSAGES
  TBB_PREVIEW_RESUMABLE_TASKS=1
  TBB_PREVIEW_TASK_GROUP_EXTENSIONS=1
  PROJECT_NAME="CMSSW"
  PROJECT_VERSION="${CMSSW_VERSION}"
  CMSSW_GIT_HASH="${CMSSW_VERSION}"
  CMS_MICRO_ARCH="${_cms_micro_arch}"
)

# What scram's boost tool defines for whatever uses boost, which is nearly
# everything. The first two are not a matter of taste. The string cuts of a
# configuration ("pt > 5 && abs(eta) < 2.4": CommonTools/Utils) are parsed by
# a Boost.Spirit "classic" grammar, and that library keeps the definitions of
# all grammars of a type in one static object, and numbers the grammars from
# another - shared by all threads without a lock, unless it is told that
# there are threads. A module that every stream has a copy of and that parses
# its cuts on its first event (GenParticlePruner) then has four threads in
# there at once: a RECO job on four threads crashed in its first events,
# one stream destroying the expressions another was still building.
add_compile_definitions(
  BOOST_SPIRIT_THREADSAFE
  PHOENIX_THREADSAFE
  BOOST_MATH_DISABLE_STD_FPCLASSIFY
  BOOST_UUID_RANDOM_PROVIDER_FORCE_POSIX
  BOOST_MPL_IGNORE_PARENTHESES_WARNING
)

# Assertions. scram does not define NDEBUG: CMSSW's assert()s are part of
# the release, a job that fails one stops there. What it turns off are the
# assertions of boost (-DBOOST_DISABLE_ASSERTS, in the project's own
# BuildFile; with them live, the nanoAOD TableOutputBranches aborts on
# taking .front() of a legitimately empty table column) and, since the eigen
# tool says EIGEN_NO_DEBUG, those of Eigen. This build defined NDEBUG
# instead, for the sake of boost's, and so had none of CMSSW's.
#
# Of the eigen tool's other two definitions, EIGEN_DONT_PARALLELIZE keeps
# Eigen from starting OpenMP threads of its own in a library compiled with
# OpenMP. EIGEN_MAX_ALIGN_BYTES=64 is not taken over: it changes the
# alignment of Eigen's fixed-size types, and holds only if everything that
# passes such a type is compiled with it. cmsdist compiles its externals so;
# the ones here are nixpkgs', with Eigen's default.
#
# macOS, which scram does not build, stays with NDEBUG: the release has not
# been compiled there without it. What to expect is what 10_6 showed on
# Linux, where three sources called assert() and had the header from boost's
# <boost/assert.hpp>, which no longer includes it once boost's assertions
# are off (gen/prepare/portability.py).
add_compile_definitions(EIGEN_DONT_PARALLELIZE)
if(APPLE)
  set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -DNDEBUG")
else()
  add_compile_definitions(BOOST_DISABLE_ASSERTS)
  if(CMSSW_CXX_STANDARD GREATER_EQUAL 20)
    add_compile_definitions(EIGEN_NO_DEBUG)
  endif()
endif()
set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -O2 -Wno-deprecated-declarations -Wno-attributes -Wno-unused-result -Wno-psabi")
# One of scram's code generation flags for gcc, in both eras:
# -fno-math-errno lets sqrt() and its like be single instructions.
#
# Not the other one, -fvisibility-inlines-hidden, which keeps inline
# functions out of a library's dynamic symbols. It was tried, and one of the
# release's plugins no longer loaded: DQM/SiPixelPhase1Common's refers to a
# thunk of SiPixelPhase1Harvester's destructor, an implicit and so an inline
# one, without having a copy, and the library that has one hides it.
# Whether a reference like that comes with its own copy is the compiler's
# choice, and this one (gcc 16, scram's is 14, at -O3) chooses differently.
#
# And not -O3, scram's level for 20_1 (10_6 was built with -O2): what it
# costs here in compile time and memory, and what it gains, is not measured.
if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
  set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -fno-math-errno")
endif()
if(CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|AMD64)$")
  set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -msse3")
endif()
# clang rejects a constexpr function that can never be a constant expression
# (10_6's approx_erf calls the non-constexpr std::abs); gcc, which the
# release is written against, accepts it. The diagnostic is an error only by
# default.
if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -Wno-invalid-constexpr")
endif()

# A dynamic_cast to a final class is, since clang 17, a single comparison of
# the object's vtable pointer against the class's vtable - correct only if a
# class has exactly one vtable in the process. On macOS it does not: a class
# with no out-of-line virtual function (no key function) gets a hidden copy
# of its vtable in every library that uses it, so the cast fails whenever the
# object was made in a different library than the cast is written in.
# CMSSW's tracker rec hits are such classes, and code like
#     auto const* hit = dynamic_cast<const SiPixelRecHit*>(rhit);
# then gets nullptr for a hit typeid() itself calls a SiPixelRecHit (the
# track associator crashed on exactly this). ELF platforms merge the copies,
# so only macOS needs the general comparison.
if(APPLE)
  include(CheckCXXCompilerFlag)
  check_cxx_compiler_flag(-fno-assume-unique-vtables CMSSW_HAVE_NO_ASSUME_UNIQUE_VTABLES)
  if(CMSSW_HAVE_NO_ASSUME_UNIQUE_VTABLES)
    set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -fno-assume-unique-vtables")
  endif()
endif()

# libc++ (the C++ library on macOS) drops the library features C++17 and
# C++20 deprecated as soon as the standard does; libstdc++, which CMSSW is
# written against, keeps most of them. 10_6 in particular still says
# std::auto_ptr in three dozen places. libc++ keeps each of them on request.
# It also has std::osyncstream, through which 20_1's FileInPath warns about
# search path elements, only as an experimental feature. The driver's
# -fexperimental-library would enable it, but also links libc++experimental,
# which the SDK's libc++ that nixpkgs uses on darwin does not have. Defining
# _LIBCPP_ENABLE_EXPERIMENTAL, as that flag does, is enough on its own:
# std::osyncstream is header-only.
# genreflex parses the same headers, so it gets the same list (below).
set(CMSSW_STDLIB_DEFINITIONS "")
if(APPLE)
  set(CMSSW_STDLIB_DEFINITIONS
    _LIBCPP_ENABLE_CXX17_REMOVED_AUTO_PTR
    _LIBCPP_ENABLE_CXX17_REMOVED_BINDERS
    _LIBCPP_ENABLE_CXX17_REMOVED_RANDOM_SHUFFLE
    _LIBCPP_ENABLE_CXX17_REMOVED_UNARY_BINARY_FUNCTION
    _LIBCPP_ENABLE_CXX17_REMOVED_UNEXPECTED_FUNCTIONS
    _LIBCPP_ENABLE_CXX20_REMOVED_BINDER_TYPEDEFS
    _LIBCPP_ENABLE_CXX20_REMOVED_NEGATORS
    _LIBCPP_ENABLE_CXX20_REMOVED_RAW_STORAGE_ITERATOR
    _LIBCPP_ENABLE_CXX20_REMOVED_TYPE_TRAITS
    _LIBCPP_ENABLE_EXPERIMENTAL)
  add_compile_definitions(${CMSSW_STDLIB_DEFINITIONS})
endif()
list(TRANSFORM CMSSW_STDLIB_DEFINITIONS PREPEND "-D" OUTPUT_VARIABLE GENREFLEX_STDLIB_DEFINITIONS)

# The memory bounds the build before the cores do, on a machine with many
# of them: half the compilations take under 0.5 GB (gcc 16), some take ten
# times that and more, and those of a kind come up together. Two limits
# follow from the memory available at configure time, half of it each.
#
# The heavy compilations share a Ninja pool, at 7 GB a job: the alpaka
# sources (RecoTracker/PixelSeeding has 17 of 4.4 to 8 GB each, the five CA
# kernels, 6.7 GB each, among them, and RecoTracker/LSTCore one of 11 GB),
# and what the configuration lists as heavy (the HGCAL and TICL plugins, of
# 2.5 to 6 GB each). gen/cmssw_cmake.py puts their targets into the pool.
#
# Everything else has the other half, at 1.25 GB a job: at their worst, the
# other compilations of a build with 23 jobs averaged 1.2 GB each. With the
# pool, that is the -j of the build (build/max_jobs, read by pkgs/cmssw.nix
# and scripts/worktree.sh), and never fewer than 10, the fixed limit it had
# before.
cmake_host_system_information(RESULT available_mib QUERY AVAILABLE_PHYSICAL_MEMORY)
math(EXPR heavy_jobs "${available_mib} / 2 / 7168")
if(heavy_jobs LESS 1)
  set(heavy_jobs 1)
endif()
set_property(GLOBAL APPEND PROPERTY JOB_POOLS heavy=${heavy_jobs})
math(EXPR max_jobs "${heavy_jobs} + ${available_mib} / 2 / 1280")
if(max_jobs LESS 10)
  set(max_jobs 10)
endif()
file(WRITE "${CMAKE_BINARY_DIR}/max_jobs" "${max_jobs}\n")
message(STATUS "at most ${max_jobs} jobs at once, ${heavy_jobs} of them heavy compilations (${available_mib} MiB available)")

if(CMSSW_WITH_ALPAKA)
  add_compile_definitions(
    ALPAKA_DEFAULT_HOST_MEMORY_ALIGNMENT=128
    ALPAKA_DISABLE_VENDOR_RNG
    ALPAKA_HAS_STD_ATOMIC_REF
  )
  # alpaka headers are needed nearly everywhere the SoA data formats appear
  include_directories(${alpaka_INCLUDE_DIRECTORIES})
endif()

# ---------------------------------------------------------------------------
# Macros for LCG/reflex dictionary generation
# ---------------------------------------------------------------------------

# Extra include directories that genreflex (which does not see the compiler
# wrapper's implicit search paths) always needs. All optional external tool
# include directories are listed here as well: the per-target collection
# below only sees the include directories of *already-configured* targets,
# so tool includes of packages configured later in the tree walk would be
# missed (empty variables expand to nothing).
set(GENREFLEX_INCLUDE_LIST "")
foreach(dir ${Boost_INCLUDE_DIRS} ${CLHEP_INCLUDE_DIRS} ${eigen_INCLUDE_DIRECTORIES}
        ${alpaka_INCLUDE_DIRECTORIES} ${tbb_INCLUDE_DIRECTORIES} ${fmt_INCLUDE_DIRECTORIES}
        ${libuuid_INCLUDE_DIRECTORIES} ${md5_INCLUDE_DIRECTORIES}
        ${hepmc_INCLUDE_DIRECTORIES} ${vdt_headers_INCLUDE_DIRECTORIES}
        ${gsl_INCLUDE_DIRECTORIES} ${fastjet_INCLUDE_DIRECTORIES}
        ${fastjet-contrib_INCLUDE_DIRECTORIES} ${heppdt_INCLUDE_DIRECTORIES}
        ${lwtnn_INCLUDE_DIRECTORIES} ${CoralBase_INCLUDE_DIRECTORIES}
        ${cpu_features_INCLUDE_DIRECTORIES} ${openssl_INCLUDE_DIRECTORIES}
        ${dd4hep_INCLUDE_DIRECTORIES} ${hls_INCLUDE_DIRECTORIES}
        ${geant4core_INCLUDE_DIRECTORIES} ${hdf5_INCLUDE_DIRECTORIES}
        ${g4hepemcore_INCLUDE_DIRECTORIES}
        ${hepmc3_INCLUDE_DIRECTORIES} ${onnxruntime_INCLUDE_DIRECTORIES}
        ${xgboost_INCLUDE_DIRECTORIES} ${pythia8_INCLUDE_DIRECTORIES}
        ${lhapdf_INCLUDE_DIRECTORIES} ${sigcpp_INCLUDE_DIRECTORIES}
        ${hls4mlEmulatorExtras_INCLUDE_DIRECTORIES} ${classlib_INCLUDE_DIRECTORIES}
        ${protobuf_INCLUDE_DIRECTORIES} ${utm_INCLUDE_DIRECTORIES}
        ${lz4_INCLUDE_DIRECTORIES} ${openmp_INCLUDE_DIRECTORIES}
        ${xtd_INCLUDE_DIRECTORIES})
  list(APPEND GENREFLEX_INCLUDE_LIST "-I${dir}")
endforeach()
list(REMOVE_DUPLICATES GENREFLEX_INCLUDE_LIST)

macro(GET_INCLUDE_COMPILER_LIST MY_TARGET)

    get_target_property(MY_INTERFACE_LINK_LIBRARIES ${MY_TARGET} INTERFACE_LINK_LIBRARIES)
    list(APPEND MY_INTERFACE_LINK_LIBRARIES ${MY_TARGET})

    set(INCLUDE_COMPILER_LIST "-I${PROJECT_SOURCE_DIR}/cmssw" ${GENREFLEX_INCLUDE_LIST})

    # Construct the compiler string for the include directories.
    foreach(lib ${MY_INTERFACE_LINK_LIBRARIES})
        if (TARGET ${lib})
            get_target_property(MY_INCLUDE_DIRECTORIES ${lib} INCLUDE_DIRECTORIES)
            if(NOT MY_INCLUDE_DIRECTORIES)
                set(MY_INCLUDE_DIRECTORIES "")
            endif()
            foreach(dir ${MY_INCLUDE_DIRECTORIES})
                if(NOT ${dir} MATCHES "${PROJECT_SOURCE_DIR}")
                    list(APPEND INCLUDE_COMPILER_LIST "-I${dir}")
                endif()
            endforeach()
        endif()
    endforeach()
    list(REMOVE_DUPLICATES INCLUDE_COMPILER_LIST)

endmacro()


macro(MAKE_GENREFLEX_COMMAND MY_TARGET MY_SOURCE MY_HEADER MY_XML)

    add_custom_command(OUTPUT ${MY_SOURCE}.cxx
        COMMAND genreflex ${CMAKE_CURRENT_SOURCE_DIR}/src/${MY_HEADER}.h
        -s ${CMAKE_CURRENT_SOURCE_DIR}/src/${MY_XML}.xml
        -o ${MY_SOURCE}.cxx
        --rootmap=${CMAKE_BINARY_DIR}/lib/lib${MY_TARGET}_${MY_SOURCE}.rootmap
        --rootmap-lib=lib${MY_TARGET}.so
        --library lib${MY_TARGET}.so --multiDict
        -DCMS_DICT_IMPL -D_REENTRANT -DGNUSOURCE -D__STRICT_ANSI__ -DCMSSW_REFLEX_DICT
        -DCMSSW_GIT_HASH
        -DALPAKA_DEFAULT_HOST_MEMORY_ALIGNMENT=128 -DALPAKA_DISABLE_VENDOR_RNG -DALPAKA_HAS_STD_ATOMIC_REF
        ${GENREFLEX_STDLIB_DEFINITIONS} ${GENREFLEX_DD4HEP_DEFINITIONS}
        ${INCLUDE_COMPILER_LIST}
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/src/${MY_HEADER}.h ${CMAKE_CURRENT_SOURCE_DIR}/src/${MY_XML}.xml
    )
    # scram compiles the dictionaries for size: LCGDICT_CXXFLAGS="-Os", in
    # place of the optimisation level (REM_LCGDICT_CXXFLAGS="-O%")
    set_source_files_properties(${CMAKE_CURRENT_BINARY_DIR}/${MY_SOURCE}.cxx PROPERTIES COMPILE_OPTIONS -Os)

endmacro()

# go into the cmssw source directory
# Every scram tool a BuildFile <use>s must be defined above. The generated
# cmssw/CMakeLists.txt lists them, each with a package that uses it, and
# calls this first: an undefined tool would otherwise expand to nothing and
# silently drop the dependency from every target that names it.
function(cmssw_check_tools)
  set(missing "")
  foreach(entry IN LISTS ARGN)
    string(REPLACE ":" ";" parts "${entry}")
    list(GET parts 0 tool)
    list(GET parts 1 pkg)
    if(NOT DEFINED ${tool}_LIBRARIES AND NOT DEFINED ${tool}_INCLUDE_DIRECTORIES
       AND NOT DEFINED ${tool}_FLAGS)
      string(APPEND missing "\n  ${tool} (used by ${pkg})")
    endif()
  endforeach()
  if(missing)
    message(FATAL_ERROR "BuildFiles use tools that gen/CMakeLists.txt does not define:${missing}")
  endif()
endfunction()

add_subdirectory(cmssw)
