# FFTJet, jet finding by scale-space clustering with FFTs (scram tool
# "fftjet", on FFTW: "fftw3"), the version cmsdist's fftjet.spec builds.
# Needed by RecoJets/FFTJetAlgorithms and FFTJetProducers, the FFTJet jet,
# pileup and energy-flow producers. hepforge's download sits behind a
# proof-of-work bot wall now; this is CMS's copy of the same tarball.
{ lib, stdenv, fetchurl, fftw, pkg-config }:

stdenv.mkDerivation rec {
  pname = "fftjet";
  version = "1.5.0";

  src = fetchurl {
    url = "https://cmsrep.cern.ch/cmssw/repos/cms/SOURCES/slc7_amd64_gcc700/external/fftjet/${version}/fftjet-${version}.tar.gz";
    hash = "sha256-prxuhkgiky5CINla/zcRpiujcQoM/FqAoZX4fIcmP1M=";
  };

  nativeBuildInputs = [ pkg-config ];
  # FFTJet's headers include fftw3.h
  propagatedBuildInputs = [ fftw ];

  configureFlags = [ "--enable-threads" ];

  # the library only: the examples bring a Fortran Pythia 6 event generator
  preBuild = "cd fftjet";

  enableParallelBuilding = true;
}
