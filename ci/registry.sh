# Source from a Bash step after setting up Docker Buildx.
manifest_digest() {
  docker buildx imagetools inspect --format '{{json .Manifest}}' "$1" |
    jq -er '.digest | select(test("^sha256:[0-9a-f]{64}$"))'
}

amd64_ref() {
  local ref="$1" digest
  digest=$(docker buildx imagetools inspect --format '{{json .Manifest}}' "$ref" |
    jq -er '
      if has("manifests") then
        [.manifests[] | select(.platform.os=="linux" and .platform.architecture=="amd64") | .digest]
        | if length == 1 then .[0] else error("Expected one linux/amd64 manifest") end
      else .digest end | select(test("^sha256:[0-9a-f]{64}$"))
    ')
  printf '%s@%s\n' "${ref%@*}" "$digest"
}

amd64_manifest() {
  local ref="$1" output="$2" platform
  docker buildx imagetools inspect --raw "$ref" > "$output"
  if jq -e 'has("manifests")' "$output" >/dev/null; then
    platform=$(jq -er '
      [.manifests[] | select(.platform.os=="linux" and .platform.architecture=="amd64") | .digest]
      | if length == 1 then .[0] else error("Expected one linux/amd64 manifest") end
    ' "$output")
    docker buildx imagetools inspect --raw "${ref%@*}@$platform" > "$output"
  fi
  jq -e '.schemaVersion == 2 and (.layers | type == "array" and length > 0)' "$output" >/dev/null
}
