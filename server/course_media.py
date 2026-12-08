"""Build a synchronized Wav2Lip track and composite it with a narrated course."""
import json
import math
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from utils.image import mirror_index
from utils.logger import logger


AVATAR_FPS = 25
FFMPEG = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
LOCAL_MP4 = ["-protocol_whitelist", "file,pipe", "-f", "mov", "-i"]
H264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]


def _probe(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", *LOCAL_MP4, path],
        capture_output=True,
    )
    if result.returncode:
        raise ValueError("无法读取课程视频，请选择可播放的 MP4 文件。")
    media = json.loads(result.stdout)
    video = next((s for s in media["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in media["streams"] if s["codec_type"] == "audio"), None)
    if video is None:
        raise ValueError("文件里没有课程画面。")
    if audio is None:
        raise ValueError("课程 MP4 没有音轨，请选择含讲解声音的视频。")
    duration = float(media["format"].get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("无法读取课程时长。")
    return video, audio, duration


def _ffmpeg_error(log):
    end = log.seek(0, 2)
    log.seek(max(0, end - 4000))
    detail = log.read().decode("utf-8", errors="replace").strip()
    logger.error("Course FFmpeg: %s", detail)
    return RuntimeError("FFmpeg 未能处理课程视频。请检查文件是否完整、磁盘空间是否充足。")


def _run_ffmpeg(args, duration, progress):
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(
            [*FFMPEG, "-progress", "pipe:1", *args],
            stdout=subprocess.PIPE, stderr=log, text=True, encoding="ascii", errors="replace",
        )
        try:
            for line in process.stdout:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.lstrip("-").isdigit():
                    progress(min(1.0, max(0.0, int(value) / (duration * 1_000_000))))
            if process.wait():
                raise _ffmpeg_error(log)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdout.close()


def _normalize_course(source, preview, progress):
    video, audio, duration = _probe(source)
    v_start = float(video.get("start_time") or 0)
    a_start = float(audio.get("start_time") or 0)
    origin = min(v_start, a_start)
    video_lead = max(0.0, v_start - origin)
    video_duration = float(video.get("duration") or duration)
    audio_duration = float(audio.get("duration") or duration)
    duration = max(video_lead + video_duration, a_start - origin + audio_duration)
    video_tail = max(0.0, duration - video_duration - video_lead)

    # Remux ordinary lecture recordings. Bake orientation and non-square pixels
    # into the picture when transcoding so browser and export use the same canvas.
    copy_video = (
        video["codec_name"] == "h264" and video.get("pix_fmt") in ("yuv420p", "yuvj420p")
        and video.get("sample_aspect_ratio", "1:1") in ("1:1", "0:1")
        and not any(s.get("rotation") for s in video.get("side_data_list", []))
        and video["width"] % 2 == 0 and video["height"] % 2 == 0
        and video_lead < .001 and video_tail < .001
    )
    video_args = ["-c:v", "copy"]
    if not copy_video:
        filters = (
            "setpts=PTS-STARTPTS,scale=w='max(2,2*round(iw*if(gt(sar,0),sar,1)/2))'"
            ":h='max(2,2*ceil(ih/2))',setsar=1,"
            f"tpad=start_duration={video_lead:.6f}:start_mode=clone:"
            f"stop_duration={video_tail:.6f}:stop_mode=clone"
        )
        video_args = ["-vf", filters, "-fps_mode", "vfr", *H264]

    audio_args = ["-c:a", "copy"]
    if audio["codec_name"] != "aac" or audio.get("profile") != "LC" or a_start - origin >= .001:
        audio_args = ["-af", "aresample=async=1:first_pts=0", "-c:a", "aac", "-b:a", "192k"]
    _run_ffmpeg(
        [*LOCAL_MP4, source, "-map", f"0:{video['index']}", "-map", f"0:{audio['index']}",
         *video_args, *audio_args, "-t", str(duration), "-movflags", "+faststart", preview],
        duration, progress,
    )
    return _probe(preview)


def _mel_windows(pcm, frame, count):
    from avatars.wav2lip.audio import melspectrogram
    from avatars.wav2lip.hparams import hparams

    # Keep block boundaries on the same mel grid as a single pass over the
    # entire soundtrack. Include context for pre-emphasis and the STFT window.
    hop = hparams.hop_size
    sample_rate = hparams.sample_rate
    steps = np.arange(frame, frame + count) * sample_rate // (hop * AVATAR_FPS)
    first_hop = max(0, int(steps[0]) - 4)
    start = first_hop * hop
    stop = (int(steps[-1]) + 16 + 4) * hop
    samples = np.zeros(stop - start, np.float32)
    pcm.seek(start * 2)
    source = np.frombuffer(pcm.read((stop - start) * 2), dtype="<i2")
    samples[:len(source)] = source.astype(np.float32) / 32768
    mel = melspectrogram(samples)
    return [mel[:, offset:offset + 16] for offset in steps - first_hop]


def _render_avatar(pcm_file, target, duration, model, avatar, batch_size, progress):
    from avatars.wav2lip_avatar import paste_lips, predict_lips

    frames, faces, coords = avatar
    height, width = frames[0].shape[:2]
    frame_count = max(1, math.ceil(duration * AVATAR_FPS - 1e-6))
    batch_size = max(1, batch_size)
    # A small block keeps audio memory bounded independently of course length.
    block_size = max(125, batch_size)
    if not pcm_file.stat().st_size:
        raise ValueError("音轨没有可解码的声音数据。")
    command = [
        *FFMPEG, "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}",
        "-r", str(AVATAR_FPS), "-i", "pipe:0", "-an", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        *H264, "-movflags", "+faststart", target,
    ]
    with pcm_file.open("rb") as pcm, tempfile.TemporaryFile() as log, subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log,
    ) as encoder:
        try:
            for first in range(0, frame_count, block_size):
                features = _mel_windows(pcm, first, min(block_size, frame_count - first))
                for offset in range(0, len(features), batch_size):
                    batch = features[offset:offset + batch_size]
                    indices = [mirror_index(len(frames), first + offset + i) for i in range(len(batch))]
                    predictions = predict_lips(model, [faces[i] for i in indices], batch)
                    for i, prediction in zip(indices, predictions):
                        image = paste_lips(frames[i], coords[i], prediction)
                        cv2.putText(image, "LiveTalking", (10, 20), cv2.FONT_HERSHEY_SIMPLEX, .3, (128, 128, 128), 1)
                        encoder.stdin.write(memoryview(image))
                    progress((first + offset + len(batch)) / frame_count)
            encoder.stdin.close()
            if encoder.wait():
                raise _ffmpeg_error(log)
        except BrokenPipeError:
            raise _ffmpeg_error(log) from None
        finally:
            if encoder.poll() is None:
                encoder.kill()
    return width + width % 2, height + height % 2


def prepare_course(source: Path, folder: Path, model, avatar, batch_size: int, progress):
    """Prepare two seekable tracks that start together at time zero."""
    with tempfile.TemporaryDirectory(dir=folder) as work_dir:
        work = Path(work_dir)
        preview, track = work / "preview.mp4", work / "avatar.mp4"
        video, _, duration = _normalize_course(source, preview, lambda p: progress(.15 * p))
        pcm = work / "narration.pcm"
        _run_ffmpeg(
            [*LOCAL_MP4, preview, "-map", "0:a:0", "-af", "aresample=16000:async=1:first_pts=0",
             "-ac", "1", "-c:a", "pcm_s16le", "-f", "s16le", pcm],
            duration, lambda p: progress(.15 + .05 * p),
        )
        aw, ah = _render_avatar(pcm, track, duration, model, avatar, batch_size, lambda p: progress(.2 + .79 * p))
        preview.replace(folder / preview.name)
        track.replace(folder / track.name)
    progress(1.0)
    return {"width": video["width"], "height": video["height"], "avatar_width": aw,
            "avatar_height": ah, "duration": duration, "fps": video.get("avg_frame_rate", "25/1")}


def export_course(folder: Path, metadata: dict, layout: dict, output: Path, progress):
    """Place the rendered avatar at the normalized geometry used by the editor."""
    w, h = metadata["width"], metadata["height"]
    aw, ah = metadata["avatar_width"], metadata["avatar_height"]
    scale = float(layout["width"])
    left, top = float(layout["x"]), float(layout["y"])
    if not (0 < scale <= 1 and 0 <= left <= 1 and 0 <= top <= 1):
        raise ValueError("数字人的大小或位置无效。")
    desired_width = w * scale
    desired_height = desired_width * ah / aw
    if left + scale > 1.00001 or top * h + desired_height > h + .01:
        raise ValueError("数字人超出了课程画面。")
    # H.264 4:2:0 needs an even-pixel box. Round independently after computing
    # both dimensions in the same coordinate system as the browser.
    overlay_w = max(2, round(desired_width / 2) * 2)
    overlay_h = max(2, round(desired_height / 2) * 2)
    x = min(w - overlay_w, round(w * left / 2) * 2)
    y = min(h - overlay_h, round(h * top / 2) * 2)
    try:
        fps = max(Fraction(AVATAR_FPS), Fraction(metadata["fps"]))
    except (ValueError, ZeroDivisionError, KeyError):
        fps = AVATAR_FPS
    filters = (
        f"[0:v]fps={fps}[slides];[1:v]scale={overlay_w}:{overlay_h},setsar=1[presenter];"
        f"[slides][presenter]overlay=x={x}:y={y}:eof_action=repeat[v]"
    )
    with tempfile.TemporaryDirectory(dir=output.parent) as work_dir:
        target = Path(work_dir) / "course.mp4"
        _run_ffmpeg(
            [*LOCAL_MP4, folder / "preview.mp4", *LOCAL_MP4, folder / "avatar.mp4",
             "-filter_complex", filters, "-map", "[v]", "-map", "0:a:0", *H264, "-c:a", "copy",
             "-t", str(metadata["duration"]), "-movflags", "+faststart", target],
            metadata["duration"], progress,
        )
        target.replace(output)
