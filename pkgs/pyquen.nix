# PYQUEN 1.5.4, jet quenching on top of Pythia 6 (scram tool "pyquen"), as
# cmsdist's pyquen.spec builds it: GeneratorInterface/PyquenInterface, and
# through Hydjet2 the heavy-ion background. The authors' server does not
# answer from outside CERN; this is CMS's copy of the release tarball.
{ lib, stdenv, fetchurl, cmake, gfortran, pythia6, lhapdf }:

stdenv.mkDerivation rec {
  pname = "pyquen";
  version = "1.5.4";

  src = fetchurl {
    url = "https://cmsrep.cern.ch/cmssw/repos/cms/SOURCES/slc7_amd64_gcc10/external/pyquen/${version}/pyquen-${version}.tar.gz";
    hash = "sha256-bXEG9imR9N7bmkVN1b6fCzQI8Q9gr+6rZozrqY/Vbrw=";
  };

  # cmsdist's: a FORMAT gfortran 15 rejects (a missing comma)
  patches = [ ./pyquen-gcc15.patch ];
  # The source has DOS line endings, which a patch kept in git with plain
  # ones does not apply to ("different line endings").
  prePatch = ''
    sed -i 's/\r$//' src/pyquen1_5.f
  '';

  nativeBuildInputs = [ cmake gfortran ];
  buildInputs = [ pythia6 lhapdf ];

  cmakeFlags = [
    "-DPYTHIA6_DIR=${pythia6}"
    "-DLHAPDF_ROOT_DIR=${lhapdf}"
  ];
}
