# JAMNIK artwork

The dachshund faces right. Its stepped pixel tail, long body, rounded paws, and hanging ear share a 128 by 64 grid. The terminal prompt cut into the flank says what it works for. The head has a long muzzle, a small round eye, and one tapered cut that separates the ear. It has no mouth: an expression comes from the pose, never from a face. Preserve the transparent eye, ear, and prompt at all sizes. Leave at least one paw height of clear space around the silhouette.

The body may be longer than on the mark, because length is the idea of the brand. Cut it behind the prompt and add a plain bar. Never make it shorter, and never stretch the head or the paws.

The custom uppercase wordmark uses paths on a 290 by 56 grid. Both the wordmark and the dog work as one-color CSS masks. Use the same color for both: ink `#141416` on light backgrounds and `#f3f3f6` on dark ones. The social preview uses white on cobalt `#1448ff`. The app icon adds a lighter sky and a darker ground: with dark icons, macOS turns a plain or graded background black and leaves this one blue. Do not use other colors.

| Asset | Use |
| --- | --- |
| `mark.svg`, `wordmark.svg` | One-color masks |
| `lockup-light.svg`, `lockup-dark.svg`, `lockup-mono.svg` | Dog and wordmark |
| `character.svg` | Engineer with a laptop and dachshund, in grayscale, for articles and slides |
| `app-icon.png` | Tauri source with a 100 px margin on a 1024 px canvas |
| `favicon.svg` | Browser icon without the desktop margin |
| `hero-light.svg`, `hero-dark.svg` | README headers. The dog digs; with reduced motion it stands still |
| `social-preview.png` | GitHub preview at 1280 by 640 px |

## Regenerate the artwork

Edit the dog and letters in [build.py](build.py). Edit the engineer in [engineer.svg](engineer.svg). The generator also writes `desktop/src/ui/dog-shape.ts`, the parts and poses the app animates.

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

Check both README headers and the 32 px icon before committing. Look at the built app in the Dock with System Settings, Appearance, set to dark icons. The white border on the dog in `character.svg` separates its back from the gray circle. Keep that border out of the standalone mark.
