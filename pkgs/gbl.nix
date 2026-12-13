{
  lib,
  stdenv,
  fetchFromGitLab,
  cmake,
  eigen,
  mille,
  root,
}:

# General Broken Lines: the track refit with multiple scattering that gives
# Millepede II its local fit, the C++ implementation. CMSSW's reference
# trajectories for the Millepede alignment are built with it (scram tool
# "gbl"). The version is cmsdist's.
stdenv.mkDerivation (finalAttrs: {
  pname = "gbl";
  version = "04-00-08";

  src = fetchFromGitLab {
    domain = "gitlab.desy.de";
    owner = "millepede";
    repo = "general-broken-lines";
    tag = "V${finalAttrs.version}";
    hash = "sha256-zJ7PywnYVkQujl019QgXMeSuF4b5rrbmBGFklLwht+4=";
  };

  sourceRoot = "${finalAttrs.src.name}/cpp";

  nativeBuildInputs = [ cmake ];

  # Mille's CMake package names the ROOT targets its library links, so ROOT
  # has to be found wherever Mille is. (Not propagated from Mille: ROOT's
  # setup hook does not bear being sourced twice in the CMSSW build.)
  buildInputs = [ root ];

  # its headers include Eigen's and Mille's
  propagatedBuildInputs = [
    eigen
    mille
  ];

  cmakeFlags = [
    # Without a Mille it finds, the project clones one from the network.
    (lib.cmakeFeature "Mille_DIR" "${mille}/cmake")
    # the standard Mille's ROOT-reading headers need
    (lib.cmakeFeature "CMAKE_CXX_STANDARD" "20")
  ];

  # a setup script for a shell, of no use here
  postInstall = ''
    rm -f $out/gblsetup.sh
  '';

  meta = {
    description = "Track refit with broken lines, the local fit of Millepede II";
    homepage = "https://gitlab.desy.de/millepede/general-broken-lines";
    license = lib.licenses.lgpl2Plus;
    platforms = lib.platforms.unix;
  };
})
