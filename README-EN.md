# dv365-LiveTalking

[中文版](README.md)

Add a lip-synced presenter to a recorded slide lecture. Select an MP4 with narration, let Wav2Lip generate the presenter's mouth movements from that audio, then position the presenter over the slides. The exported MP4 keeps the lecture's soundtrack. The workbench also supports live WebRTC playback and recording from text or uploaded audio.

## First-time setup

Install Git, Python 3.12, and FFmpeg. Add the directory containing `ffmpeg` and `ffprobe` to your `PATH`. The commands below use the CUDA 12.8 build of PyTorch tested on Windows with an RTX 5090. For other hardware or driver configurations, see the [PyTorch version table](https://pytorch.org/get-started/previous-versions/).

Clone the repository and enter the project directory.

```shell
git clone https://github.com/dv365lab/dv365-LiveTalking.git
cd dv365-LiveTalking
```

On Windows, run these commands in PowerShell. The double-click launcher uses the `.venv` created here.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On Linux, run these commands from the same project directory.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r requirements.txt
```

### Install the model and sample presenter

Download `wav2lip256.pth` and `wav2lip256_avatar1.tar.gz` from either source. [Quark Drive](https://pan.quark.cn/s/83a750323ef0) · [Google Drive](https://drive.google.com/drive/folders/1FOC_MD6wdogyyX_7V1d4NDIO7P9NlSAJ?usp=sharing)

1. Place `wav2lip256.pth` in `models/` and rename it to `wav2lip.pth`.
2. Extract the archive and place the `wav2lip256_avatar1` directory in `data/avatars/`. The files and directories `coords.pkl`, `face_imgs/`, and `full_imgs/` should sit directly inside `data/avatars/wav2lip256_avatar1/`.

## Start the workbench

On Windows, double-click **启动数字人.bat** in the project directory. The launcher opens the browser when the server is ready. Keep its console window open during use. Running the launcher again opens the workbench if a server with the same configuration is already running. [Open local workbench](http://127.0.0.1:8010/index.html)

On Linux, start the server in the activated environment, then open the local workbench.

```bash
python app.py --transport webrtc --model wav2lip --avatar_id wav2lip256_avatar1 --stun= --REF_FILE zh-CN-XiaoxiaoNeural
```

### Add a presenter to a recorded lecture

1. Open **课程视频合成** in the workbench. Click **选择课程 MP4** and select the narrated lecture. [Open course editor](http://127.0.0.1:8010/course.html)
2. When **预览已就绪** appears, click **播放** to play the preview. Scrub the timeline to check lip sync and slide transitions.
3. Drag the presenter to reposition it. Resize it using the top-left handle or the slider.
4. Click **导出合成 MP4** to download the finished video. The server also saves the export under `data/record/课程合成/`.

### Record a live avatar

On the home page, click **开始连接** to connect. When the avatar appears, click **开始录制** to start recording. Use **Echo 复读** in the text panel to read a script aloud, or upload a WAV in the audio panel. When playback ends, click **停止录制**, then **下载录像**. Live recordings are saved as `data/record/<session ID>.mp4`.

To create a presenter from your own footage, upload a video with a clearly visible face in the avatar manager. Select **Wav2Lip** and use a face size of **256**. [Open avatar manager](http://127.0.0.1:8010/avatars.html)

## Configuration and APIs

Choose the model, avatar, TTS provider, and transport in [config.yaml](config.yaml). The live engine supports WebRTC, RTMP, and virtual-camera output. The course editor uses Wav2Lip. Use [.env.example](.env.example) to configure credentials for additional TTS and LLM providers.

- [Live API](docs/api.md) covers WebRTC sessions, text and audio inputs, recording, and custom actions.
- [Avatar API](docs/avatar_api.md) covers avatar generation tasks and avatar management.
- [Admin API](docs/admin_api.md) covers global settings and session monitoring.
- [Virtual camera guide](docs/virtualcam_guide.md) describes how to use the avatar as a local camera source.

## License and attribution

This project builds on *LiveTalking: Real-Time Interactive Streaming Digital Human Framework* by Hengzhong Li (2025). This repository adds a Windows double-click launcher and a workflow for compositing a presenter with a narrated MP4. The source code is distributed under the [Apache License 2.0](LICENSE).

Videos developed with this project and published on platforms such as Bilibili, WeChat Channels, and Douyin must include the LiveTalking watermark and logo.
