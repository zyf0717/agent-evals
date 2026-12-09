#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
    echo "Usage: $0 <image-digest-size.tsv>" >&2
    exit 2
fi

registry=127.0.0.1:5000
skopeo=quay.io/skopeo/stable@sha256:2d55d2055726ea4646bf53793e6d9faf13ad59e50202c91b20b89649c5d8ac94
manifest_type=application/vnd.oci.image.manifest.v1+json,application/vnd.docker.distribution.manifest.v2+json
curl -fsS --max-time 5 "http://$registry/v2/" >/dev/null

cached_digest() {
    local image=$1
    curl --silent --fail --head --max-time 5 --header "Accept: $manifest_type" \
        "http://$registry/v2/${image%:*}/manifests/${image##*:}" |
        awk 'tolower($1) == "docker-content-digest:" { sub(/\r$/, "", $2); print $2 }'
}

total=0
failures=0
while IFS=$'\t' read -r image digest size; do
    total=$((total + 1))
    if [[ $(cached_digest "$image") == "$digest" ]]; then
        echo "[$total] Cached $image"
        continue
    fi
    echo "[$total] Copying $image ($size compressed bytes)"
    if docker run --rm --network host --label com.agent-evals.role=registry-seed "$skopeo" \
        copy --quiet --preserve-digests --retry-times 2 --image-parallel-copies 2 \
        --dest-tls-verify=false "docker://${image%:*}@$digest" "docker://$registry/$image" &&
        [[ $(cached_digest "$image") == "$digest" ]]; then
        echo "[$total] Cached $image"
    else
        echo "[$total] Failed to cache $image" >&2
        failures=$((failures + 1))
    fi
done < "$1"

echo "$((total - failures))/$total images cached"
(( total > 0 && failures == 0 ))
