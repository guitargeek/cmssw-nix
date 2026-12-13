{
  lib,
  stdenv,
  fetchFromGitLab,
  cmake,
  gfortran,
  zlib,
  root,
}:

# Mille: the writer and reader of Millepede II's binary files (the records of
# measurements and derivatives that pede fits), split off from Millepede II
# as a library of its own. CMSSW's Millepede alignment writes its records
# with it (scram tool "mille": libMille2 and libMilleC), and GBL is built on
# it. The version is cmsdist's.
stdenv.mkDerivation (finalAttrs: {
  pname = "mille";
  version = "01-01-03";

  src = fetchFromGitLab {
    domain = "gitlab.desy.de";
    owner = "millepede";
    repo = "Mille";
    tag = "V${finalAttrs.version}";
    hash = "sha256-Qebg+maAkpKOVYfB97Zj7dnQlyj+liknqCTT8h4Uzko=";
  };

  # (gfortran: the project also compiles a Fortran module, MilleF)
  nativeBuildInputs = [
    cmake
    gfortran
  ];

  # ROOT for the records written as ROOT trees, as in cmsdist
  buildInputs = [ root ];

  # zlib for the compressed binary files: what links libMille2 links it too
  propagatedBuildInputs = [ zlib ];

  # The project sets CMAKE_CXX_FLAGS itself and leaves the C++ standard to
  # the compiler's default: with ROOT's headers it has to be ROOT's.
  cmakeFlags = [ (lib.cmakeFeature "CMAKE_CXX_STANDARD" "20") ];

  # It installs its CMake package files into <prefix>/cmake, where
  # find_package(Mille) looks too, and a setup script for a shell into the
  # prefix itself, which is of no use here.
  postInstall = ''
    rm -f $out/milleStandaloneSetup.sh
  '';

  meta = {
    description = "Writer and reader of Millepede II binary files";
    homepage = "https://millepede.pages.desy.de/Mille/";
    license = lib.licenses.lgpl2Plus;
    platforms = lib.platforms.unix;
  };
})
