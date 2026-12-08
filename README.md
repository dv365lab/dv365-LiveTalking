# dv365-LiveTalking

[English](README-EN.md)

上传一段已经配好音的 PPT 讲课视频，Wav2Lip 会用原声生成数字人口型。你可以在预览中拖动、缩放人物，再导出保留原声的 MP4。工作台也支持用文字或配音驱动数字人、通过 WebRTC 实时预览和录制。

## 首次安装

准备 Git、Python 3.12 和 FFmpeg，把包含 `ffmpeg` 和 `ffprobe` 的目录加入 `PATH`。以下命令使用已在 Windows 和 RTX 5090 上验证过的 CUDA 12.8 版 PyTorch。其他设备可查阅 [PyTorch 安装版本表](https://pytorch.org/get-started/previous-versions/)。

先克隆仓库并进入项目目录。

```shell
git clone https://github.com/dv365lab/dv365-LiveTalking.git
cd dv365-LiveTalking
```

在 Windows PowerShell 中安装依赖。双击启动脚本使用这里创建的 `.venv`。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Linux 可以在同一项目目录中运行以下命令。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r requirements.txt
```

### 准备模型和示例形象

从任一下载源获取 `wav2lip256.pth` 和 `wav2lip256_avatar1.tar.gz`。[夸克网盘](https://pan.quark.cn/s/83a750323ef0) · [Google Drive](https://drive.google.com/drive/folders/1FOC_MD6wdogyyX_7V1d4NDIO7P9NlSAJ?usp=sharing)

1. 把 `wav2lip256.pth` 放入 `models/` 并重命名为 `wav2lip.pth`。
2. 解压形象包，把 `wav2lip256_avatar1` 文件夹放入 `data/avatars/`。`coords.pkl`、`face_imgs/` 和 `full_imgs/` 应直接位于 `data/avatars/wav2lip256_avatar1/` 下。

## 启动工作台

Windows 双击项目根目录的 **启动数字人.bat**，浏览器会在服务就绪后打开。使用期间请保留服务窗口。相同配置的服务已在运行时，再次双击会直接打开工作台。[打开本地工作台](http://127.0.0.1:8010/index.html)

Linux 在已激活的项目环境中运行以下命令，然后打开本地工作台。

```bash
python app.py --transport webrtc --model wav2lip --avatar_id wav2lip256_avatar1 --stun= --REF_FILE zh-CN-XiaoxiaoNeural
```

### 合成 PPT 讲课视频

1. 从首页进入 **课程视频合成**，点 **选择课程 MP4**，选中带讲解音轨的视频。[打开课程视频合成](http://127.0.0.1:8010/course.html)
2. 等待 **预览已就绪**，点击 **播放**。拖动时间轴可以检查不同幻灯片上的人物位置和口型。
3. 拖动人物调整位置，用左上角手柄或右侧滑块调整大小。
4. 点击 **导出合成 MP4** 下载成片。服务端也会在 `data/record/课程合成/` 下保存导出文件。

### 录制实时口播

在首页点 **开始连接**，等人物出现后点 **开始录制**。在文本驱动中选 **Echo 复读**，输入台词并发送，或在音频驱动中上传一段配音。播完后点 **停止录制** 和 **下载录像**。实时录像保存在 `data/record/<会话 ID>.mp4`。

需要制作自己的形象时，在形象管理中上传一段正脸清晰的视频，选择 **Wav2Lip**，将 **Face 大小** 设为 **256**。[打开形象管理](http://127.0.0.1:8010/avatars.html)

## 配置与 API

模型、形象、TTS 和传输方式由 [config.yaml](config.yaml) 配置。实时引擎支持 WebRTC、RTMP 和虚拟摄像头输出，课程合成使用 Wav2Lip。接入需要凭据的 TTS 或 LLM 服务时，按 [.env.example](.env.example) 设置相应变量。

- [实时接口](docs/api.md)涵盖 WebRTC 会话、文本和音频驱动、录制与动作编排。
- [形象接口](docs/avatar_api.md)涵盖形象生成任务与形象管理。
- [管理接口](docs/admin_api.md)涵盖全局配置与会话监控。
- [虚拟摄像头指南](docs/virtualcam_guide.md)说明如何把数字人画面输出到本机摄像头设备。

## 许可与署名

本项目基于 Hengzhong Li 的 *LiveTalking: Real-Time Interactive Streaming Digital Human Framework*（2025）。本仓库增加了 Windows 双击启动和课程 MP4 合成功能。代码采用 [Apache License 2.0](LICENSE)。

基于本项目开发并发布在 B 站、视频号、抖音等平台上的视频需带上 LiveTalking 水印和标识。
