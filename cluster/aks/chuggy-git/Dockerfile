# The git service's image (./git.yaml): nginx, fcgiwrap and git's smart-HTTP
# backend, for linux/amd64 and linux/arm64, built by the AKS build system from
# this directory (../build-system/runs/build-chuggy-git-run.yaml). What gtr
# runs, ynohat/git-http-backend, is amd64 alone and runs as root; this runs as
# any user, so the pod picks one and the namespace can enforce `restricted`.
#
# Only the binaries. nginx's configuration is ./git-http.yaml's, and each
# process is a container of its own in ./git.yaml, started by its command
# there; the packages' own configuration and service files are unused.
FROM docker.io/library/alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2

# git-daemon carries /usr/libexec/git-core/git-http-backend; git, the
# upload-pack and receive-pack it runs; busybox, the /bin/sh a repository's
# pre-receive hook runs under.
RUN apk add --no-cache fcgiwrap git git-daemon nginx

USER 65532:65532
