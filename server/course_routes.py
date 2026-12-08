"""Upload a narrated course, prepare synchronized preview tracks, and export its layout."""

import asyncio
import math
import re
import shutil
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from urllib.parse import quote

from aiohttp import BodyPartReader, web

from utils.logger import logger


@dataclass
class Course:
    folder: Path
    title: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: str = "preparing"
    progress: int = 0
    metadata: dict = field(default_factory=dict)
    error: str = ""
    output: Path | None = None
    cancelled: Event = field(default_factory=Event)
    last_used: float = field(default_factory=time.monotonic)

    def status(self):
        result = dict(id=self.id, state=self.state, progress=self.progress, **self.metadata)
        base = f"/api/courses/{self.id}"
        if self.metadata:
            result.update(source_url=f"{base}/source", avatar_url=f"{base}/avatar")
        if self.output:
            result["download_url"] = f"{base}/download/{quote(self.output.name, safe='')}"
        if self.error:
            result["error"] = self.error
        return result


def read_layout(data, metadata):
    if not isinstance(data, dict):
        raise ValueError("请提供人物的位置和大小。")
    values = [data.get(key) for key in ("x", "y", "width")]
    if not all(type(v) in (int, float) and 0 <= v <= 1 and math.isfinite(v) for v in values):
        raise ValueError("人物的位置或大小无效。")
    x, y, width = values
    height = width * metadata["width"] / metadata["height"] * metadata["avatar_height"] / metadata["avatar_width"]
    if width == 0 or x + width > 1.000001 or y + height > 1.000001:
        raise ValueError("请将数字人完整放在课件画面内。")
    return {"x": x, "y": y, "width": width}


def error_response(message, status):
    return web.json_response({"error": message}, status=status)


class CourseStudio:
    def __init__(self, opt, model, avatar, port):
        self.opt = opt
        self.model = model
        self.avatar = avatar
        data_root = Path(getattr(opt, "data_path", "data"))
        self.work_dir = data_root / "course-work" / str(port)
        self.output_dir = data_root / "record" / "课程合成"
        self.courses = {}
        self.workers = set()
        self.render_slot = asyncio.Semaphore(1)

    def get(self, request):
        course = self.courses.get(request.match_info["id"])
        if course:
            course.last_used = time.monotonic()
        return course

    async def upload(self, request):
        if self.opt.model != "wav2lip":
            return error_response("课程口型合成需要使用 Wav2Lip 模型启动工作台。", 409)
        if request.content_type != "multipart/form-data":
            return error_response("请选择带讲解音轨的 MP4 文件。", 400)
        folder = None
        try:
            reader = await request.multipart()
            async for part in reader:
                if isinstance(part, BodyPartReader) and part.name == "file":
                    break
            else:
                return error_response("没有收到课程文件。", 400)
            name = Path((part.filename or "").replace("\\", "/")).name
            if not name.lower().endswith(".mp4"):
                return error_response("请选择 MP4 格式的课程视频。", 400)
            self.work_dir.mkdir(parents=True, exist_ok=True)
            folder = Path(tempfile.mkdtemp(prefix="course-", dir=self.work_dir))
            course = Course(folder, name[:-4])
            with (folder / "source.mp4").open("wb") as destination:
                while chunk := await part.read_chunk(1024 * 1024):
                    await asyncio.to_thread(destination.write, chunk)
                if destination.tell() == 0:
                    return error_response("课程视频为空，请重新选择文件。", 400)
            self.courses[course.id] = course
            self.schedule(course)
            folder = None  # The worker owns the uploaded file from here.
            return web.json_response(course.status(), status=202)
        except (ValueError, AssertionError):
            return error_response("课程上传不完整，请重新选择文件。", 400)
        except OSError:
            logger.exception("Course upload failed")
            return error_response("课程文件保存失败，请检查连接和磁盘空间。", 500)
        finally:
            if folder:
                await asyncio.to_thread(shutil.rmtree, folder, True)

    def schedule(self, course, layout=None):
        task = asyncio.create_task(self.process(course, layout))
        self.workers.add(task)
        task.add_done_callback(self.workers.discard)

    async def process(self, course, layout):
        loop = asyncio.get_running_loop()
        previous = -1

        def report(fraction):
            nonlocal previous
            if course.cancelled.is_set():
                raise InterruptedError("课程任务已取消。")
            percent = max(0, min(99, int(fraction * 100)))
            if percent != previous:
                previous = percent
                loop.call_soon_threadsafe(setattr, course, "progress", percent)

        folder = course.folder
        pending = folder / "export.partial.mp4"
        try:
            from server.course_media import prepare_course, export_course

            async with self.render_slot:
                if course.cancelled.is_set():
                    return
                if layout is None:
                    source = folder / "source.mp4"
                    course.metadata = await asyncio.to_thread(
                        prepare_course, source, folder, self.model, self.avatar, self.opt.batch_size, report
                    )
                    source.unlink(missing_ok=True)
                    course.state = "ready"
                else:
                    await asyncio.to_thread(export_course, folder, course.metadata, layout, pending, report)
                    if course.cancelled.is_set():
                        return
                    export_dir = self.output_dir / course.id
                    export_dir.mkdir(parents=True, exist_ok=True)
                    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", course.title).strip(" .")[:60]
                    output = export_dir / f"课程-{title}-{uuid.uuid4().hex[:12]}.mp4"
                    pending.replace(output)
                    course.output = output
                    course.state = "done"
                course.progress = 100
        except Exception as exc:
            if not course.cancelled.is_set():
                logger.exception("Course %s failed during %s", course.id, course.state)
                course.error = str(exc) or "视频处理失败。"
                course.state = "ready" if course.metadata else "failed"
        finally:
            course.last_used = time.monotonic()
            if course.cancelled.is_set() or course.state == "failed":
                await asyncio.to_thread(shutil.rmtree, folder, True)
            else:
                pending.unlink(missing_ok=True)

    async def status(self, request):
        course = self.get(request)
        if not course:
            return error_response("课程预览已关闭，请重新选择文件。", 404)
        return web.json_response(course.status(), headers={"Cache-Control": "no-store"})

    async def export(self, request):
        try:
            data = await request.json()
        except ValueError:
            return error_response("无法读取人物布局。", 400)
        course = self.get(request)
        if not course:
            return error_response("课程预览已关闭，请重新选择文件。", 404)
        if course.state not in ("ready", "done"):
            return error_response("请等当前视频处理完成后再导出。", 409)
        try:
            layout = read_layout(data, course.metadata)
        except ValueError as exc:
            return error_response(str(exc), 400)
        course.state, course.progress, course.error = "exporting", 0, ""
        self.schedule(course, layout)
        return web.json_response(course.status(), status=202)

    async def media(self, request):
        course = self.get(request)
        if not course or not course.metadata:
            raise web.HTTPNotFound()
        filename = "preview.mp4" if request.match_info["track"] == "source" else "avatar.mp4"
        return web.FileResponse(course.folder / filename)

    async def download(self, request):
        course_id = request.match_info["id"]
        filename = request.match_info["filename"]
        if (not re.fullmatch("[0-9a-f]{32}", course_id) or
                not re.fullmatch(r'课程-[^<>:"/\\|?*\x00-\x1f]*-[0-9a-f]{12}\.mp4', filename)):
            raise web.HTTPNotFound()
        output = self.output_dir / course_id / filename
        if not output.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(output, headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename, safe="")
        })

    async def discard(self, course):
        self.courses.pop(course.id, None)
        course.cancelled.set()
        if course.state not in ("preparing", "exporting"):
            await asyncio.to_thread(shutil.rmtree, course.folder, True)

    async def remove(self, request):
        course = self.get(request)
        if course:
            await self.discard(course)
        return web.Response(status=204)

    async def lifetime(self, app):
        # This port is already exclusively bound at startup. Scratch left by an
        # interrupted run on the same port is no longer tied to a usable preview.
        for folder in self.work_dir.glob("course-*"):
            if folder.is_dir() and not folder.is_symlink():
                await asyncio.to_thread(shutil.rmtree, folder, True)

        async def expire():
            while True:
                await asyncio.sleep(3600)
                for course in list(self.courses.values()):
                    if course.state not in ("preparing", "exporting") and time.monotonic() - course.last_used > 86400:
                        await self.discard(course)

        cleanup = asyncio.create_task(expire())
        try:
            yield
        finally:
            cleanup.cancel()
            await asyncio.gather(cleanup, return_exceptions=True)
            for course in list(self.courses.values()):
                await self.discard(course)
            await asyncio.gather(*self.workers, return_exceptions=True)


def setup_course_routes(app, opt, model, avatar, port):
    studio = CourseStudio(opt, model, avatar, port)
    base = "/api/courses/{id}"
    app.router.add_post("/api/courses", studio.upload)
    app.router.add_get(base, studio.status)
    app.router.add_delete(base, studio.remove)
    app.router.add_post(base + "/export", studio.export)
    app.router.add_get(base + "/{track:source|avatar}", studio.media)
    app.router.add_get(base + "/download/{filename}", studio.download)
    app.cleanup_ctx.append(studio.lifetime)
