"""录屏与剪辑：ffmpeg gdigrab 抓屏，分段录制拼成 mp4；附带裁剪 / 转 GIF 工具。

设计取舍（暂停）：
- gdigrab 没有真正的暂停语义。给 ffmpeg 的 stdin 发 'p' 只是暂停「处理循环」，
  Windows 下 stdin 是管道不是控制台，按键路径依赖构建与版本；即使生效，抓屏线程
  仍在跑，恢复后时间戳会出现空洞或长时间冻结帧，音画也会漂。
- 因此这里选「分段录制 + concat 拼接」：每次 resume 起一个新 ffmpeg 进程写独立
  分片，stop 时用 concat demuxer 无损拼接（失败再退回重编码）。参数完全一致
  （同编码器/分辨率/fps/pix_fmt），片段各自以 IDR 开头，拼接点干净、可裁剪。
- 代价：暂停瞬间有一次进程退出/重启（约 0.3~1 s 空档），这是分段法的固有缝隙。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QRect

__all__ = ["ENV_FFMPEG", "KNOWN_FFMPEG", "LOOPBACK_HINTS", "RecordError", "Recorder",
           "extract_frame", "find_ffmpeg", "probe_duration", "to_gif", "trim_video"]

# ffmpeg 定位顺序：调用方显式传入 > 环境变量 PPIN_FFMPEG > 本机已知路径 > PATH
ENV_FFMPEG = "PPIN_FFMPEG"
KNOWN_FFMPEG: tuple[str, ...] = (r"C:\DDDD\app\MediaElch\vendor\ffmpeg.exe",)

# 常见的系统声回环设备名（dshow 里按子串匹配）；默认首选 virtual-audio-capturer
LOOPBACK_HINTS: tuple[str, ...] = (
    "CABLE Output",
    "立体声混音",
    "Stereo Mix",
    "VoiceMeeter Output",
    "Line In",
)

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_AUDIO_DEV_RE = re.compile(r'\]\s+"([^"]+)"\s+\(audio\)')


class RecordError(RuntimeError):
    """录屏/剪辑统一异常：消息里带 ffmpeg 的最后几行输出。"""


def find_ffmpeg(explicit: str | None = None) -> str:
    """按优先级找一个可用的 ffmpeg.exe，找不到抛 RecordError。"""
    candidates: list[str | None] = [explicit, os.environ.get(ENV_FFMPEG), *KNOWN_FFMPEG,
                                    shutil.which("ffmpeg")]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return str(Path(cand))
    raise RecordError("找不到 ffmpeg：请传入路径、设置 PPIN_FFMPEG，或把 ffmpeg.exe 放进 PATH")


def _run(cmd: Sequence[str], timeout: float = 600.0) -> subprocess.CompletedProcess[str]:
    """跑一条 ffmpeg 命令，失败时把 stderr 尾部塞进异常。"""
    try:
        proc = subprocess.run(list(cmd), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except FileNotFoundError as exc:
        raise RecordError(f"无法执行 {cmd[0]}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RecordError(f"ffmpeg 超时（{timeout:.0f} s）: {' '.join(cmd[:8])} …") from exc
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()[-6:]
        raise RecordError("ffmpeg 失败: " + " | ".join(tail))
    return proc


def probe_duration(path: str | Path, ffmpeg: str | None = None) -> float:
    """读媒体时长（秒）。优先进 ffprobe，没有就用 `ffmpeg -i` 的 Duration 行。"""
    p = Path(path)
    if not p.is_file():
        raise RecordError(f"文件不存在: {p}")
    ff = find_ffmpeg(ffmpeg)
    probe = Path(ff).with_name("ffprobe.exe")
    if probe.is_file():
        out = _run([str(probe), "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1", str(p)], timeout=30)
        try:
            return float(out.stdout.strip())
        except ValueError:
            pass
    # 兜底：ffmpeg -i 把元数据打到 stderr，返回码 1 属正常，不看返回码
    try:
        proc = subprocess.run([ff, "-hide_banner", "-i", str(p)], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise RecordError(f"读取时长超时: {p}") from exc
    m = _DURATION_RE.search(proc.stderr or "")
    if not m:
        raise RecordError(f"读不出时长: {p}")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def trim_video(src: str | Path, start: float, end: float,
               dst: str | Path | None = None, *, ffmpeg: str | None = None,
               crf: int = 20) -> Path:
    """按时间区间裁剪并重编码，返回输出路径；失败抛 RecordError。

    入点用 `-ss` 前置（快速定位），时长用 `-t` 显式给出，避免 `-to` 在
    seek 前后语义不一致的坑。有音轨就一起带，没有也不报错（`-map 0:a?`）。
    """
    s = Path(src)
    if not s.is_file():
        raise RecordError(f"源文件不存在: {s}")
    t0, t1 = max(0.0, float(start)), float(end)
    if t1 <= t0:
        raise RecordError(f"结束时间必须大于开始时间: {t0} → {t1}")
    out = Path(dst) if dst else s.with_name(f"{s.stem}_trim{s.suffix or '.mp4'}")
    out.parent.mkdir(parents=True, exist_ok=True)
    ff = find_ffmpeg(ffmpeg)
    _run([ff, "-y", "-hide_banner", "-nostats", "-loglevel", "error",
          "-ss", f"{t0:.3f}", "-i", str(s), "-t", f"{t1 - t0:.3f}",
          "-map", "0:v:0", "-map", "0:a?",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", str(int(crf)),
          "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "160k",
          "-movflags", "+faststart", str(out)])
    if not out.is_file() or out.stat().st_size == 0:
        raise RecordError(f"ffmpeg 返回成功但没有产物: {out}")
    return out


def to_gif(src: str | Path, dst: str | Path | None = None, fps: int = 12,
           width: int = 640, *, ffmpeg: str | None = None,
           dither: str = "bayer:bayer_scale=3") -> Path:
    """转 GIF（两遍调色板：palettegen/paletteuse），返回输出路径；失败抛 RecordError。"""
    s = Path(src)
    if not s.is_file():
        raise RecordError(f"源文件不存在: {s}")
    f, w = max(1, int(fps)), max(16, int(width))
    out = Path(dst) if dst else s.with_name(f"{s.stem}.gif")
    out.parent.mkdir(parents=True, exist_ok=True)
    ff = find_ffmpeg(ffmpeg)
    graph = (
        f"[0:v] fps={f},scale={w}:-1:flags=lanczos,split [full][pal];"
        f"[pal] palettegen=max_colors=256:stats_mode=diff [colors];"
        f"[full][colors] paletteuse=dither={dither}"
    )
    _run([ff, "-y", "-hide_banner", "-nostats", "-loglevel", "error",
          "-i", str(s), "-filter_complex", graph, "-loop", "0", str(out)])
    if not out.is_file() or out.stat().st_size == 0:
        raise RecordError(f"ffmpeg 返回成功但没有产物: {out}")
    return out


def extract_frame(src: str | Path, at: float = 0.5, width: int = 480,
                  dst: str | Path | None = None, *, ffmpeg: str | None = None) -> Path:
    """抽一帧到 png（预览用）。"""
    s = Path(src)
    if not s.is_file():
        raise RecordError(f"源文件不存在: {s}")
    out = Path(dst) if dst else Path(tempfile.gettempdir()) / f"ppin_frame_{os.getpid()}.png"
    ff = find_ffmpeg(ffmpeg)
    _run([ff, "-y", "-hide_banner", "-nostats", "-loglevel", "error",
          "-ss", f"{max(0.0, float(at)):.3f}", "-i", str(s),
          "-frames:v", "1", "-vf", f"scale={max(16, int(width))}:-2",
          str(out)], timeout=30)
    if not out.is_file():
        raise RecordError(f"没有抽到帧: {s}")
    return out


def _dshow_audio_devices(ffmpeg: str) -> list[str]:
    """列 DirectShow 音频设备名（`-list_devices` 固定返回 1，不看返回码）。"""
    proc = subprocess.run([ffmpeg, "-hide_banner", "-list_devices", "true",
                           "-f", "dshow", "-i", "dummy"], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=20)
    return _AUDIO_DEV_RE.findall(proc.stderr or "")


def _audio_input_works(ffmpeg: str, device: str) -> tuple[bool, str]:
    """空跑 0.2 s 验证 dshow 设备能打开（被独占/禁用会在这里失败，而不是录到一半死掉）。"""
    try:
        proc = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-loglevel", "error",
                               "-f", "dshow", "-i", f"audio={device}",
                               "-t", "0.2", "-f", "null", "-"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if proc.returncode == 0:
        return True, ""
    tail = (proc.stderr or "").strip().splitlines()[-1:] or ["未知错误"]
    return False, tail[0][:180]


class Recorder:
    """gdigrab 区域录屏，支持暂停/继续（分段 + concat，见模块头注释）。"""

    def __init__(self, ffmpeg: str, fps: int = 30, *,
                 audio_device: str = "virtual-audio-capturer",
                 audio_fallbacks: Sequence[str] | None = None,
                 keep_segments: bool = False) -> None:
        self.ffmpeg = ffmpeg or ""
        self.fps = max(1, int(fps))
        self.audio_device = audio_device
        self.audio_fallbacks = tuple(audio_fallbacks) if audio_fallbacks is not None else LOOPBACK_HINTS
        self.keep_segments = keep_segments

        self._state = "idle"                 # idle | recording | paused
        self._rect = QRect()
        self._target: Path | None = None
        self._seg_dir: Path | None = None
        self._seg_path: Path | None = None
        self._segs: list[Path] = []
        self._proc: subprocess.Popen[bytes] | None = None
        self._log = None                      # 当前分片的 stderr 文件句柄
        self._log_path: Path | None = None
        self._audio_used: str | None = None
        self._dshow_cache: list[str] | None = None

        self.audio_note: str = ""             # 音频决策说明（回退原因 / 实际用的设备）
        self.last_error: str = ""             # 最近一次失败的 ffmpeg 输出尾部
        self.dropped_segments: list[str] = []  # 拼接时被判定不可用的分片说明

        self._t_resume = 0.0
        self._accum = 0.0

    # ---- 状态 ----
    @property
    def running(self) -> bool:
        """真的在抓屏：暂停态算运行中，进程意外退出则不算。"""
        if self._state == "idle":
            return False
        if self._state == "paused":
            return True
        return self._proc is not None and self._proc.poll() is None

    @property
    def paused(self) -> bool:
        return self._state == "paused"

    @property
    def path(self) -> Path | None:
        return self._target

    @property
    def segment_count(self) -> int:
        return len(self._segs)

    @property
    def audio_used(self) -> str | None:
        """本次实际使用的 dshow 设备名；无声录制为 None。"""
        return self._audio_used

    @property
    def segments(self) -> tuple[Path, ...]:
        """已收尾的分片路径（stop 后默认清理，文件可能已不存在，仅作诊断）。"""
        return tuple(self._segs)

    def elapsed(self) -> float:
        """已录时长（秒），扣除暂停区间；停止后返回总时长。"""
        if self._state == "recording":
            return self._accum + max(0.0, time.monotonic() - self._t_resume)
        return self._accum

    # ---- 录制 ----
    def start(self, rect: QRect, out_dir: Path, audio: bool = False) -> Path:
        """开录，返回目标 mp4 路径（stop 时才真正落盘）。

        rect 按 gdigrab 的虚拟桌面坐标（物理像素，左上角原点），宽高会自动取偶数；
        非 100% DPI 缩放下 Qt 给的是逻辑像素，需调用方先换算。
        audio=True 时开录前会空跑 0.2 s 验证 dshow 设备（dshow 打开实测约 1.8 s），
        验证不过就带说明回退无声，不会录到一半才发现没声音。
        """
        if self._state != "idle":
            raise RecordError("已经在录制，先调用 stop()")
        if self.ffmpeg:
            if not Path(self.ffmpeg).is_file():
                raise RecordError(f"找不到 ffmpeg: {self.ffmpeg}")
        else:
            self.ffmpeg = find_ffmpeg()
        r = QRect(rect).normalized()
        w, h = r.width() - r.width() % 2, r.height() - r.height() % 2
        if w < 2 or h < 2:
            raise RecordError(f"录制区域太小: {rect.width()}x{rect.height()}")
        self._rect = QRect(int(r.x()), int(r.y()), w, h)

        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        target = out / f"record_{stamp}.mp4"
        n = 2
        while target.exists():
            target = out / f"record_{stamp}_{n}.mp4"
            n += 1
        self._out_dir = out
        self._target = target
        self._seg_dir = out / f".ppin_{stamp}_seg"
        self._seg_dir.mkdir(parents=True, exist_ok=True)
        self._log_path = self._seg_dir / "ffmpeg.log"
        self._segs.clear()
        self.dropped_segments.clear()
        self.last_error = ""
        self.audio_note = ""

        self._audio_used = self._negotiate_audio(audio)
        try:
            self._spawn_segment()
        except RecordError:
            shutil.rmtree(self._seg_dir, ignore_errors=True)
            self._seg_dir = None
            self._proc = None
            raise
        self._state = "recording"
        self._accum = 0.0
        self._t_resume = time.monotonic()
        return target

    def pause(self) -> None:
        """暂停：优雅收尾当前分片（发 q 等 mp4 写完）。"""
        if self._state == "paused":
            return
        if self._state != "recording":
            raise RecordError("没有在录制")
        self._accum += max(0.0, time.monotonic() - self._t_resume)
        self._stop_segment()
        self._state = "paused"

    def resume(self) -> None:
        """继续：新起一个分片，参数与首片一致，供 concat 直接拼。"""
        if self._state == "recording":
            return
        if self._state != "paused":
            raise RecordError("没有在录制")
        self._spawn_segment()
        self._state = "recording"
        self._t_resume = time.monotonic()

    def stop(self) -> Path | None:
        """停止并落盘：单分片直接改名，多分片 concat；没有有效帧返回 None。"""
        if self._state == "idle":
            return None
        if self._state == "recording":
            self._accum += max(0.0, time.monotonic() - self._t_resume)
        if self._proc is not None:
            self._stop_segment()
        self._state = "idle"

        usable = self._usable_segments()
        if not usable:
            self.last_error = self.last_error or "录制没有产生任何有效帧（分片为空或被截断）"
            self._cleanup_segments()
            return None
        assert self._target is not None
        if len(usable) == 1:
            os.replace(usable[0], self._target)
        else:
            self._concat(usable, self._target)
        self._cleanup_segments()
        return self._target

    # ---- 内部：音频 ----
    def _negotiate_audio(self, audio: bool) -> str | None:
        if not audio:
            return None
        if self._dshow_cache is None:
            try:
                self._dshow_cache = _dshow_audio_devices(self.ffmpeg)
            except (OSError, subprocess.SubprocessError) as exc:
                self._dshow_cache = []
                self.audio_note = f"枚举 dshow 设备失败（{exc}），已回退无声录制"
                return None
        devices = self._dshow_cache
        if not devices:
            self.audio_note = "系统没有 DirectShow 音频输入设备，已回退无声录制"
            return None
        tried: set[str] = set()
        failures: list[str] = []
        for want in (self.audio_device, *self.audio_fallbacks):
            for name in devices:
                if name in tried or want.lower() not in name.lower():
                    continue
                tried.add(name)
                ok, why = _audio_input_works(self.ffmpeg, name)
                if not ok:
                    failures.append(f"{name}: {why}")
                    continue
                if want != self.audio_device:
                    self.audio_note = (
                        f"未找到 {self.audio_device!r}，改用 {name!r} 采集系统声")
                else:
                    self.audio_note = f"音频设备：{name!r}"
                return name
        detail = ("；".join(failures[:2]) if failures
                  else "dshow 里只有：" + "、".join(devices))
        self.audio_note = f"没有可用的系统声设备（{detail}），已回退无声录制"
        return None

    # ---- 内部：分片进程 ----
    def _video_args(self) -> list[str]:
        r = self._rect
        return ["-f", "gdigrab", "-framerate", str(self.fps), "-draw_mouse", "1",
                "-offset_x", str(r.x()), "-offset_y", str(r.y()),
                "-video_size", f"{r.width()}x{r.height()}", "-i", "desktop"]

    def _segment_cmd(self, seg: Path) -> list[str]:
        cmd = [self.ffmpeg, "-y", "-hide_banner", "-nostats", "-loglevel", "error",
               *self._video_args()]
        if self._audio_used:
            cmd += ["-f", "dshow", "-i", f"audio={self._audio_used}"]
        cmd += ["-map", "0:v:0"]
        if self._audio_used:
            cmd += ["-map", "1:a:0", "-c:a", "aac", "-b:a", "160k",
                    "-ar", "48000", "-ac", "2"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-pix_fmt", "yuv420p", "-g", str(self.fps * 2), str(seg)]
        return cmd

    def _spawn_segment(self) -> None:
        assert self._seg_dir is not None and self._log_path is not None
        seg = self._seg_dir / f"seg_{len(self._segs):03d}.mp4"
        self._seg_path = seg
        self._log = open(self._log_path, "ab")
        self._log.write(f"\n# segment {seg.name} @ {time.strftime('%H:%M:%S')}\n".encode())
        self._log.flush()
        try:
            self._proc = subprocess.Popen(self._segment_cmd(seg), stdin=subprocess.PIPE,
                                          stdout=subprocess.DEVNULL, stderr=self._log)
        except OSError as exc:
            self._close_log()
            raise RecordError(f"启动 ffmpeg 失败: {exc}") from exc
        # 只等一个很短的窗口抓「启动即死」（gdigrab 参数错会立刻退出）；
        # 音频可用性已在 _negotiate_audio 里空跑验证过，这里不再长等，避免录进额外前摇。
        time.sleep(0.12)
        if self._proc.poll() is not None:
            # 音频设备抢不到（独占/被禁用）时先降级，再判真失败
            if self._audio_used:
                note = self._tail_log()
                self._stop_segment()
                if self._segs and self._segs[-1] == seg:
                    self._segs.pop()          # 打不开设备的空壳不算分片
                self._audio_used = None
                last = (note.splitlines() or ["（无 stderr 输出）"])[-1][:160]
                self.audio_note = ("音频设备启动失败，已回退无声录制：" +
                                   (self.audio_note + "；" if self.audio_note else "") + last)
                self._spawn_segment()
                return
            err = self._tail_log()
            self._stop_segment()
            raise RecordError(f"ffmpeg 启动即退出: {err}")

    def _stop_segment(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None:
            if proc.poll() is None:
                try:
                    if proc.stdin is not None:
                        proc.stdin.write(b"q")
                        proc.stdin.flush()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.terminate()          # mp4 可能没有 moov，后续会校验剔除
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=3)
            try:
                if proc.stdin is not None:
                    proc.stdin.close()
            except OSError:
                pass
        self._close_log()
        seg = self._seg_path
        self._seg_path = None
        if seg is not None and seg.is_file() and seg.stat().st_size > 0:
            self._segs.append(seg)

    def _close_log(self) -> None:
        if self._log is not None:
            try:
                self._log.flush()
                self._log.close()
            except OSError:
                pass
            self._log = None

    def _tail_log(self, lines: int = 6) -> str:
        if self._log_path is None or not self._log_path.is_file():
            return ""
        try:
            text = self._log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return "\n".join(text.strip().splitlines()[-lines:])

    # ---- 内部：落盘 ----
    def _usable_segments(self) -> list[Path]:
        """剔除被 kill 截断/时长读不出的分片，避免整段拼接失败。"""
        ok: list[Path] = []
        for seg in self._segs:
            if not seg.is_file() or seg.stat().st_size == 0:
                self.dropped_segments.append(f"{seg.name}: 空文件")
                continue
            try:
                probe_duration(seg, self.ffmpeg)
            except RecordError:
                self.dropped_segments.append(f"{seg.name}: moov 缺失或不可解析")
                continue
            ok.append(seg)
        return ok

    def _concat(self, segs: list[Path], target: Path) -> None:
        assert self._seg_dir is not None
        listing = self._seg_dir / "concat.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in segs),
                           encoding="utf-8")
        base = [self.ffmpeg, "-y", "-hide_banner", "-nostats", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", str(listing)]
        try:
            _run([*base, "-c", "copy", "-movflags", "+faststart", str(target)])
        except RecordError as exc:
            # 分片参数一致时 copy 必过；不过说明有 SPS/时间基差异，退回重编码
            self.last_error = f"无损拼接失败，已重编码：{exc}"
            _run([*base, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                  "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                  "-movflags", "+faststart", str(target)])

    def _cleanup_segments(self) -> None:
        """只清本工具刚建的分片目录（out_dir/.ppin_*_seg），keep_segments 可保留。"""
        if self.keep_segments or self._seg_dir is None:
            return
        shutil.rmtree(self._seg_dir, ignore_errors=True)
        self._seg_dir = None
        self._log_path = None
