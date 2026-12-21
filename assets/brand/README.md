# JAMNIK artwork

The dachshund faces right. Its stepped pixel tail, long body, rounded paws, and hanging ear share a 128 by 64 grid. The terminal prompt cut into the flank matches the prompt on the laptop. Preserve the transparent eye, smile, ear, and prompt at all sizes. Keep the original aspect ratio. Leave at least one paw height of clear space around the silhouette.

The custom uppercase wordmark uses paths on a 290 by 56 grid. Both the wordmark and the dog work as CSS masks. Use the same color for both. Keep every illustration in grayscale, including hair, skin, and gradient stops. Each RGB triplet must have three equal channels. Use graphite `#191919` on light backgrounds and chalk `#f7f7f7` on dark backgrounds.

| Asset | Use |
| --- | --- |
| `mark.svg`, `wordmark.svg` | One-color masks |
| `lockup-light.svg`, `lockup-dark.svg`, `lockup-mono.svg` | Dog and wordmark |
| `character.svg` | Engineer with a laptop and dachshund |
| `app-icon.png` | Tauri source with a 100 px margin on a 1024 px canvas |
| `favicon.svg` | Browser icon without the desktop margin |
| `hero-light.svg`, `hero-dark.svg` | README headers |
| `social-preview.png` | GitHub preview at 1280 by 640 px |

## Regenerate the artwork

Edit the dog and letters in [build.py](build.py). Edit the engineer in [engineer.svg](engineer.svg). The generator combines both drawings in the character, README headers, and preview.

Install librsvg for `rsvg-convert`. Run these commands from the repository root.

```sh
python3 assets/brand/build.py
cd desktop
output=$(mktemp -d)
pnpm tauri icon ../assets/brand/app-icon.png -o "$output"
for file in $(git ls-files src-tauri/icons); do
    cp "$output/${file##*/}" "$file"
done
```

Check both README headers and the 32 px icon before committing. The white border on the illustrated dog separates its back from the gray circle. Keep that border out of the standalone mark.
