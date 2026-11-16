# Files of a cms-data package that is not on GitHub. cmsdist builds a few
# of its data packages from a tarball on cmsrep.cern.ch instead (cmsdist's
# data/data-<package>.file), the forward calorimeters' shower libraries
# among them: gigabytes of ROOT files, of which a job reads one. The tarball
# is streamed through tar and only the named files are kept, so neither it
# nor the rest of its contents reaches the store. The result is a directory
# of those files: the src of a repository in pkgs/cms-data.nix.
{ lib, stdenvNoCC, curl, cacert }:

{ name, url, files, hash }:

stdenvNoCC.mkDerivation {
  inherit name;
  nativeBuildInputs = [ curl ];
  SSL_CERT_FILE = "${cacert}/etc/ssl/certs/ca-bundle.crt";
  impureEnvVars = lib.fetchers.proxyImpureEnvVars;
  outputHashMode = "recursive";
  outputHash = hash;
  preferLocalBuild = true;
  buildCommand = ''
    mkdir unpacked $out
    curl --fail --location --retry 3 --retry-delay 10 ${lib.escapeShellArg url} \
      | tar -xz -C unpacked --wildcards ${lib.escapeShellArgs (map (f: "*/${f}") files)}
    for f in ${lib.escapeShellArgs files}; do
      find unpacked -type f -name "$f" -exec mv {} $out/ \;
      test -f "$out/$f"
    done
    chmod 0444 $out/*
  '';
}
