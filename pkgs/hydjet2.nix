# HYDJET++ 2.4.4, the heavy-ion event generator (scram tool "hydjet2"), as
# cmsdist's hydjet2.spec builds it: GeneratorInterface/Hydjet2Interface. Its
# particle and decay tables go where CMSSW looks them up,
# data/externals/hydjet2 (the release adds data/ to CMSSW_SEARCH_PATH).
{ lib, stdenv, fetchurl, cmake, gfortran, pythia6, pyquen, lhapdf, root }:

stdenv.mkDerivation rec {
  pname = "hydjet2";
  version = "2.4.4";

  src = fetchurl {
    url = "http://lav01.sinp.msu.ru/~igor/hydjet++/hydjet2-${version}.tar.gz";
    hash = "sha256-vp+wB7nKdfMsE1J0uS4pgwo11En13WzOgGYzsM1nHQc=";
  };

  # cmsdist's: FORMATs gfortran 15 rejects (missing commas)
  patches = [ ./hydjet2-gcc15.patch ];

  nativeBuildInputs = [ cmake gfortran ];
  buildInputs = [ pythia6 pyquen lhapdf root ];

  # its CMakeLists runs root-config (ROOT itself as a nativeBuildInput would
  # bring a setup hook that expects to run in ROOT's own environment)
  preConfigure = ''
    export PATH=${root}/bin:$PATH
  '';

  cmakeFlags = [
    "-DPYQUEN_DIR=${pyquen}"
    "-DPYTHIA6_DIR=${pythia6}"
    "-DLHAPDF_ROOT_DIR=${lhapdf}"
    "-DROOTSYS=${root}"
  ];

  postInstall = ''
    mkdir -p $out/data/externals/hydjet2
    mv $out/share/* $out/data/externals/hydjet2/
    rmdir $out/share
  '';
}
