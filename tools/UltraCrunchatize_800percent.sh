#!/usr/bin/env bash
set -euo pipefail

INPUT_DIR="/home/gorizza/Pictures/Crunchatize/ultra crunchatize me"
BASE_OUTPUT_DIR="/home/gorizza/Pictures/Crunchatize"
OUTPUT_DIR="$BASE_OUTPUT_DIR/ultracrunched$(date +%F)"

finish() {
  if [[ -t 0 ]]; then
    echo
    read -r -p "Press Enter to close..." _ || true
  fi
}
trap finish EXIT

if ! command -v magick >/dev/null 2>&1; then
  echo "Error: ImageMagick ('magick') is not installed."
  exit 1
fi

if [[ ! -d "$INPUT_DIR" ]]; then
  echo "Error: Input folder not found: $INPUT_DIR"
  exit 1
fi

# Never overwrite results from a previous run.
if [[ -e "$OUTPUT_DIR" ]]; then
  n=2
  while [[ -e "${OUTPUT_DIR}_$n" ]]; do
    ((n+=1))
  done
  OUTPUT_DIR="${OUTPUT_DIR}_$n"
fi
mkdir -p "$OUTPUT_DIR"

shopt -s nullglob nocaseglob
processed=0
skipped=0

for file in "$INPUT_DIR"/*.{jpg,jpeg,png,webp,gif,tif,tiff,avif,bmp}; do
  [[ -f "$file" ]] || continue
  filename="${file##*/}"
  stem="${filename%.*}"
  output="$OUTPUT_DIR/${stem}_ultracrunched.png"

  # Avoid name collisions for inputs like photo.jpg and photo.png.
  if [[ -e "$output" ]]; then
    suffix=2
    while [[ -e "$OUTPUT_DIR/${stem}_ultracrunched_${suffix}.png" ]]; do
      ((suffix+=1))
    done
    output="$OUTPUT_DIR/${stem}_ultracrunched_${suffix}.png"
  fi

  echo "Crunching: $filename"
  # 200x200 maximum -> 256 dithered colors -> 800% point scaling.
  # Each intermediate pixel becomes a sharp 8x8 block; final size <= 1600x1600.
  # For animated GIFs, use the first frame only.
  if magick "${file}[0]" \
    -auto-orient \
    -resize '200x200>' \
    -dither FloydSteinberg \
    -colors 256 \
    -sample '100%' \
    -dither None \
    "PNG8:$output"; then
    ((processed+=1))
  else
    echo "  Error processing $filename" >&2
    rm -f -- "$output"
    ((skipped+=1))
  fi
done

echo
echo "Done: $processed image(s) converted; $skipped skipped."
echo "Output: $OUTPUT_DIR"
