"use strict";

const el = id => document.getElementById(id);
const base = el("courseVideo");
const avatar = el("avatarVideo");
const box = el("avatarBox");
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
let active = null;
let layout;
let gesture = null;

function status(message, percent = null, error = false) {
    el("status").textContent = message;
    el("status").classList.toggle("error", error);
    el("progress").hidden = percent === null;
    if (percent !== null) el("progress").value = percent;
}

function timeLabel(seconds) {
    const total = Math.max(0, Math.floor(seconds || 0));
    const minutes = Math.floor(total / 60);
    const last = String(total % 60).padStart(2, "0");
    if (minutes < 60) return minutes + ":" + last;
    return Math.floor(minutes / 60) + ":" + String(minutes % 60).padStart(2, "0") + ":" + last;
}

function updateTime() {
    const duration = active?.meta?.duration || 0;
    el("seek").value = base.currentTime || 0;
    el("time").textContent = timeLabel(base.currentTime) + " / " + timeLabel(duration);
}

function setControls() {
    const ready = Boolean(active?.ready);
    const locked = !ready || active.exporting;
    for (const id of ["play", "seek"]) el(id).disabled = !ready;
    for (const id of ["size", "reset", "export"]) el(id).disabled = locked;
    box.tabIndex = locked ? -1 : 0;
    box.setAttribute("aria-disabled", String(locked));
}

function resetPreview() {
    gesture = null;
    for (const media of [base, avatar]) {
        media.pause();
        media.removeAttribute("src");
        media.load();
    }
    base.hidden = box.hidden = el("download").hidden = true;
    el("placeholder").hidden = false;
    el("placeholderText").textContent = "选择课程 MP4 后预览";
    el("stage").style.removeProperty("--ratio");
    el("dimensions").textContent = "";
    el("sizeValue").textContent = "—";
    el("play").textContent = "播放";
    updateTime();
    setControls();
}

function coursePath(context) {
    return "/api/courses/" + encodeURIComponent(context.id);
}

async function api(context, suffix = "", options = {}) {
    const response = await fetch(coursePath(context) + suffix, {
        ...options, signal: context.controller.signal, cache: "no-store"
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "请求失败，HTTP " + response.status);
    return data;
}

function upload(file, context) {
    return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        const abort = () => xhr.abort();
        context.controller.signal.addEventListener("abort", abort, {once: true});
        xhr.open("POST", "/api/courses");
        xhr.responseType = "json";
        xhr.upload.onprogress = event => {
            if (active !== context || !event.lengthComputable) return;
            const pct = Math.round(event.loaded * 100 / event.total);
            status("正在上传课程视频 " + pct + "%", pct);
        };
        xhr.onload = () => {
            const data = xhr.response || {};
            if (xhr.status >= 200 && xhr.status < 300 && data.id) resolve(data);
            else reject(new Error(data.error || "上传失败，HTTP " + xhr.status));
        };
        xhr.onerror = () => reject(new Error("无法连接本机服务，请检查服务窗口。"));
        xhr.onabort = () => reject(new DOMException("上传已取消", "AbortError"));
        xhr.onloadend = () => context.controller.signal.removeEventListener("abort", abort);
        const form = new FormData();
        form.append("file", file);
        xhr.send(form);
    });
}

async function waitForJob(context, job, busyState, message) {
    while (job.state === busyState) {
        context.controller.signal.throwIfAborted();
        const pct = clamp(Math.round(job.progress || 0), 0, 100);
        status(message + " " + pct + "%", pct);
        await new Promise(resolve => setTimeout(resolve, 800));
        job = await api(context);
    }
    if (job.error || job.state === "failed") throw new Error(job.error || "处理失败，请重新选择课程。");
    return job;
}

function loadVideo(media, url, signal) {
    return new Promise((resolve, reject) => {
        const cleanup = () => {
            media.removeEventListener("loadeddata", loaded);
            media.removeEventListener("error", failed);
            signal.removeEventListener("abort", aborted);
        };
        const loaded = () => { cleanup(); resolve(); };
        const failed = () => { cleanup(); reject(new Error("无法播放预览视频，请检查服务并重新选择课程。")); };
        const aborted = () => { cleanup(); reject(new DOMException("预览已取消", "AbortError")); };
        signal.throwIfAborted();
        media.addEventListener("loadeddata", loaded);
        media.addEventListener("error", failed);
        signal.addEventListener("abort", aborted, {once: true});
        media.src = url;
        media.load();
    });
}

// All layout values use the course frame as their coordinate space.
function place(x, y, width) {
    const {factor, minWidth, maxWidth} = active;
    width = clamp(width, minWidth, maxWidth);
    const height = Math.min(1, width * factor);
    layout = {x: clamp(x, 0, 1 - width), y: clamp(y, 0, 1 - height), width};
    box.style.left = layout.x * 100 + "%";
    box.style.top = layout.y * 100 + "%";
    box.style.width = width * 100 + "%";
    box.style.height = height * 100 + "%";
    el("size").value = width * 100;
    el("sizeValue").textContent = Number((width * 100).toFixed(1)) + "%";
    if (!el("download").hidden) {
        el("download").hidden = true;
        status("布局已更新，可重新导出。");
    }
}

function defaultLayout() {
    const width = Math.min(.22, .42 / active.factor, active.maxWidth);
    place(1 - .025 - width, 1 - .025 - width * active.factor, width);
}

function resizeFromCorner(previous, width) {
    const bounded = clamp(width, active.minWidth, active.maxWidth);
    place(previous.x + previous.width - bounded,
          previous.y + (previous.width - bounded) * active.factor, bounded);
}

async function selectFile(file) {
    if (!/\.mp4$/i.test(file.name) || !file.size) {
        status("请选择带讲解音轨的 MP4 文件。", null, true);
        return;
    }
    if (active) {
        active.controller.abort();
        if (active.id) fetch(coursePath(active), {method: "DELETE"}).catch(() => {});
    }
    const context = {file, controller: new AbortController(), ready: false, exporting: false};
    active = context;
    resetPreview();
    el("fileName").textContent = file.name;
    el("fileName").hidden = false;
    el("placeholderText").textContent = "正在准备课程预览…";
    status("正在上传课程视频", 0);
    try {
        const uploaded = await upload(file, context);
        context.id = uploaded.id;
        if (context !== active) {
            fetch(coursePath(context), {method: "DELETE"}).catch(() => {});
            return;
        }
        const meta = await waitForJob(context, uploaded, "preparing", "正在处理讲解音频与口型");
        if (active !== context) return;
        if (!meta.source_url || !meta.avatar_url) throw new Error("缺少预览视频，请重新选择课程。");
        context.meta = meta;
        status("正在载入预览…");
        await Promise.all([
            loadVideo(base, meta.source_url, context.controller.signal),
            loadVideo(avatar, meta.avatar_url, context.controller.signal)
        ]);
        if (active !== context) return;
        context.ready = true;
        const ratio = meta.width / meta.height;
        context.factor = ratio * meta.avatar_height / meta.avatar_width;
        context.maxWidth = Math.min(1, 1 / context.factor);
        context.minWidth = Math.min(context.maxWidth, Math.max(2 / meta.width, context.maxWidth * .08));
        el("stage").style.setProperty("--ratio", ratio);
        el("size").min = context.minWidth * 100;
        el("size").max = context.maxWidth * 100;
        el("size").step = context.maxWidth / 2;
        el("seek").max = meta.duration;
        el("dimensions").textContent = meta.width + " × " + meta.height;
        el("placeholder").hidden = true;
        base.hidden = box.hidden = false;
        defaultLayout();
        setControls();
        updateTime();
        status("预览已就绪。");
    } catch (error) {
        if (context !== active) return;
        el("placeholderText").textContent = "课程预览未就绪";
        status(error.message, null, true);
    }
}

el("file").addEventListener("change", event => {
    const file = event.target.files[0];
    event.target.value = "";
    if (file) selectFile(file);
});

function syncAvatar(force) {
    if (!active?.ready || !Number.isFinite(avatar.duration)) return;
    const target = Math.min(base.currentTime, avatar.duration);
    if (force || Math.abs(avatar.currentTime - target) > .1) avatar.currentTime = target;
}

base.addEventListener("timeupdate", () => { updateTime(); syncAvatar(false); });
base.addEventListener("seeking", () => { avatar.pause(); syncAvatar(true); });
base.addEventListener("seeked", () => syncAvatar(true));
base.addEventListener("waiting", () => avatar.pause());
base.addEventListener("pause", () => { avatar.pause(); el("play").textContent = "播放"; });
base.addEventListener("ended", () => { avatar.pause(); el("play").textContent = "重播"; });
base.addEventListener("playing", () => {
    if (!active?.ready || base.paused) return;
    const context = active;
    syncAvatar(false);
    el("play").textContent = "暂停";
    avatar.play().catch(error => {
        if (active !== context || error.name === "AbortError") return;
        base.pause();
        status("数字人预览播放失败，请再点一次播放。", null, true);
    });
});
el("play").addEventListener("click", () => {
    if (!base.paused) {
        base.pause();
        avatar.pause();
        return;
    }
    if (base.ended) base.currentTime = 0;
    const context = active;
    base.play().catch(error => {
        if (active === context && error.name !== "AbortError") status("课程视频播放失败，请重新载入。", null, true);
    });
});
el("seek").addEventListener("input", event => {
    base.currentTime = Number(event.target.value);
    syncAvatar(true);
    updateTime();
});

el("reset").addEventListener("click", defaultLayout);
el("size").addEventListener("input", event => resizeFromCorner(layout, Number(event.target.value) / 100));
box.addEventListener("pointerdown", event => {
    if (!active?.ready || active.exporting || event.button !== 0 || gesture) return;
    event.preventDefault();
    box.focus({preventScroll: true});
    box.setPointerCapture(event.pointerId);
    gesture = {id: event.pointerId, x: event.clientX, y: event.clientY, initial: layout,
               resize: event.target === el("resizeGrip")};
});
box.addEventListener("pointermove", event => {
    if (gesture?.id !== event.pointerId || !active?.ready || active.exporting) return;
    const rect = el("stage").getBoundingClientRect();
    const dx = (event.clientX - gesture.x) / rect.width;
    const dy = (event.clientY - gesture.y) / rect.height;
    const initial = gesture.initial;
    if (gesture.resize) {
        // Project pointer motion onto the avatar diagonal, preserving its aspect ratio.
        const slope = active.meta.avatar_height / active.meta.avatar_width;
        const delta = (dx + dy * rect.height / rect.width * slope) / (1 + slope * slope);
        resizeFromCorner(initial, initial.width - delta);
    } else {
        place(initial.x + dx, initial.y + dy, initial.width);
    }
});
box.addEventListener("lostpointercapture", () => { gesture = null; });
box.addEventListener("keydown", event => {
    if (!active?.ready || active.exporting) return;
    const directions = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
    const direction = directions[event.key];
    if (!direction) return;
    event.preventDefault();
    const step = event.shiftKey ? .05 : .01;
    place(layout.x + direction[0] * step, layout.y + direction[1] * step, layout.width);
});

el("export").addEventListener("click", async () => {
    const context = active;
    if (!context?.ready || context.exporting) return;
    context.exporting = true;
    setControls();
    el("download").hidden = true;
    status("正在导出合成视频", 0);
    try {
        const started = await api(context, "/export", {
            method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(layout)
        });
        const result = await waitForJob(context, started, "exporting", "正在导出合成视频");
        if (active !== context) return;
        if (!result.download_url) throw new Error("没有收到下载地址，请重新导出。");
        const link = el("download");
        link.href = result.download_url;
        link.download = context.file.name.replace(/\.mp4$/i, "") + "-数字人.mp4";
        link.hidden = false;
        status("导出完成。");
        link.click();
    } catch (error) {
        if (active === context) status(error.message, null, true);
    } finally {
        context.exporting = false;
        if (active === context) setControls();
    }
});
