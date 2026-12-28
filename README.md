# Goosekicker

A Discord bot for Bad People.

## What

It's a bot that will make a GIF (well, AVIF) of your friend's avatar getting kicked.

## Why

Because it's fun!

## How

The bot works by combining multiple layers with the avatar:

| Background | UV Map | Matte | Avatar |
| - | - | - | - |
| ![base](repo/base.png) | ![uv](repo/uv.png) | ![matte](repo/matte.png) | ![avatar](repo/avatar.png) |

When combined using an unholy ffmpeg `filter_complex` incanation this gets us the following:

![output](repo/output.png)

# Setup

The bot requires Python 3.14. The easiest way to run it is via `uv`:
```bash
uv run src/main.py config.toml
```

Assets are not included.

## Asset Creation

Assets were created using Davinci Resolve in roughly the following workflow:

- Create animation/mask/etc. with all layers in Resolve
- Export background layer
- Export UV map layer
- Export matte

### Detailed instructions

I already had a project with an animated avatar, so the process was roughly as follows:

#### Background

Disable all other tracks, just export as regular MP4 with H.264 or HEVC. Nothing special here.

#### UV Map

- Create new Fusion Composition
  + Add "Background", uncheck "Auto Resolution", set size to the avatar size (1024x1024 in my case), and set Depth to "float32"
  + Add "Custom Tool", in "Channels" set Red to `x`, Green to `1-y`, Blue to `0`, and Alpha to `1`
- Create a new track above the avatar one, insert the fusion composition, then copy the animation keyframes
  + Copy on the avatar video in its track, then right click "Paste Attributes" and check all the transform/animation related ones
- Disable all other tracks
- Export as MOV with FFV1, RGB 16-bit, Data Levels set to "Full"

#### Holdout Matte

- Edit the Fusion Composition from the previous set so that Red, Green, and Blue are all `1`
- If you don't have any foreground elements: Export as MOV with FFV1 with 8-bit YUV 4:2:0, Data Levels set to "Full"
- If you do have foreground elements: Make sure their channels are all black
  + In my case I just used "Magic Mask" to isolate some elements in Fusion, so I added a "BrightnessContrast" element with Gain set to `0.0` to clamp the foreground element to pure black
  + Re-enable foreground track, check that the preview shows it as a black element covering your white avatar stand-in where it should
  + Export as MOV with FFV1 with 8-bit YUV 4:2:0, Data Levels set to "Full"

### Packing and Testing

Finally, combine all of them into one MKV file (note: make sure to adjust the frame-rate for the `-r` parameter):
```bash
ffmpeg \
  -i uv.mov \
  -i matte.mov \
  -i .\base.mp4 \
  -filter_complex "[0:v]format=gbrp16le,lutrgb=r=round(val*1023/65535):g=round(val*1023/65535),extractplanes=r+g[x0][y0];[x0]format=gray16le[x];[y0]format=gray16le[y];[1:v]format=gray[m]" \
  -map "[x]" \
  -map "[y]" \
  -map "[m]" \
  -map 2:v \
  -c:v ffv1 \
  -level 3 \
  -coder 1 \
  -context 1 \
  -g 1 \
  -slices 4 \
  -r 24000/1001 \
  -c:v:3 copy \
  -y assets_tgp.mkv
````
The `filter_complex` here splits the UV map into two separate 16-bit grayscale streams that are normalised to the `0-1023` range FFmpeg wants, and the matte is converted to 8-bit grayscale. UV and Matte streams are encoded as lossless FFV1 again, and the base video is just copied.

To make sure everything worked, run the following comand (an explanation for the `filter_complex` graph is in `src/ffmpeg.py`):

```bash
ffmpeg \
  -y \
  -i .\avatar.gif \
  -i assets_tgp.mkv \
  -filter_complex "[0:v]fps=24000/1001,loop=loop=-1:size=256:start=0,scale=1024:1024,format=rgba,settb=1/24000,setpts=N*1001[src];[1:v:0]settb=1/24000,setpts=N*1001[x];[1:v:1]settb=1/24000,setpts=N*1001[y];[1:v:2]settb=1/24000,setpts=N*1001[m];[src][x][y]remap[remapped];[remapped][m]alphamerge[fg];[1:v:3]settb=1/24000,setpts=N*1001[base];[base][fg]overlay=shortest=1,format=yuv420p[out]" \
  -map "[out]" \
  -an \
  -r 24000/1001 \
  -c:v libsvtav1 \
  -preset 8 \
  -crf 32 \
  -pix_fmt yuv420p \
  -svtav1-params fast-decode=1:lp=2 \
  -shortest \
  -loop 0 \
  .\output.mp4
````

## AI Disclosure

None of the content in this repository is AI generated.
