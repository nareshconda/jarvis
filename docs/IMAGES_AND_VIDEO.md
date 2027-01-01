# Pictures and video

Files named here are in [`deploy/image_and_video/`](../deploy/image_and_video/).

## Pictures: Stable Diffusion

Jarvis uses the API of AUTOMATIC1111, which Forge has too:

```bash
SD_DIR=~/stable-diffusion-webui-forge ./start_sd.sh
```

```
DEVICE1_SD_URL=http://192.168.1.21:7860     # default: port 7860 on that PC
SD_HEAVY_MODEL=the name as the web UI lists it
```

`SD_LIGHT_MODEL` and `SD_MAC_MODEL` do the same for the second PC and the Mac.

## Video: ComfyUI

| Engine | Needs |
|---|---|
| `freevideo` | a Mac with Apple silicon, or an NVIDIA RTX 30 or newer |
| `wan` (Wan 2.2, GGUF) | any NVIDIA card with 8 GB or more |

**Wan on a Linux PC:** install ComfyUI in `~/ComfyUI` with the nodes `ComfyUI-GGUF` and `ComfyUI-VideoHelperSuite`, put the
models named in `.env` (`WAN_HIGH_GGUF`, `WAN_LOW_GGUF`, `WAN_CLIP`, `WAN_VAE`) in its folders, and run `start_comfyui_wan.sh`.
Then set `DEVICE2_VIDEO_ENGINE=wan`.

**FreeVideo:** install it, then run `start_freevideo.sh` on a Mac or `start_freevideo_lan.sh` on Linux, and set
`MAC_VIDEO_ENGINE` or `DEVICE1_VIDEO_ENGINE=freevideo`.

Longer clips are made in parts, each starting from the last frame of the one before.

## Only running while they are used

These programs fill the graphics card. With `DEVICEn_MANAGE_APPS=1`, Jarvis starts one when you ask for a picture, waits
until the card is free, and stops it again. It needs `DEVICEn_SSH_USER` with a key, and these services in
`~/.config/systemd/user/` on that PC, changed to where you installed things:

| PC | Pictures | Video |
|---|---|---|
| `DEVICE1` | `jarvis-sd.service` | `jarvis-freevideo.service` |
| `DEVICE2` | `stable-diffusion.service` | `comfyui-wan.service` |

On `DEVICE1` they listen on that PC only, and Jarvis comes in over SSH.
