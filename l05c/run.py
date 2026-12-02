"""xiaogpt L05C 适配入口 v4.5（直连 + 对话记录回声过滤）

相对 v3 的关键修正（用户实测：小爱仍先念「这个我暂时还回答不上」/
「这可把我难住了」，之后才播千问回答）：

1) 根因：L05C **不会让新的 player_play_music URL 抢占原生云端 TTS，
   只会排到它后面**。所以 v3 的「静音抢占」不是抢占而是排队，小爱念完
   才轮到我们。L05C 专版（Skylarrkuo/xiaogpt device.py）与 xiaogpt
   issue 94 都实测：player_pause / player_stop / ubus 空列表都停不住，
   只有 MIoT siid5-aiid4「执行文本指令」`5-4 停止播放 #0` 能真正掐断。

2) 之前 `5-4` 走不通不是「接口被撤回」，而是 miservice 3.0.1 的
   UA_MIIO 仍是 2020 年的 iOS-14.4 / 米家 6.0.103，客户端已被下线，
   api.io.mi.com 一律返回 -127 client withdraw。本模块在导入时把
   miservice.miioservice.UA_MIIO（miio_request 运行时读取的全局常量）
   换成仍在服务的安卓 UA。实测：换后 `2-1` 返回 [9]、
   `5-4 停止播放 #0` 返回 code 0。

3) 时序照 L05C 专版：对话记录比声音先到 —— 判定命中后**立刻**发一条
   停止指令（这一枪落在她刚出声那一刻），之后等 2.5 秒让云端命令落地
   再播自己的回答；**只发一条**，重复会产生迟到命令误杀自己的音频。

4) 回复触发改为「回答开头窗口内词干匹配」，补齐 L05C 实测的 3 套话术
   （被你问住了 / 这可把我难住了 / 我暂时还回答不上）与用户给的变体。
   空回答、超 40 字长回答一律不接管，避免抢走闹钟/音乐/正常讲解。

5) 保持 v3 的零音量干预：全程不调用 player_set_volume，不动 DNS/路由
   与 miot 闹钟接口；触发条件窄，定闹钟等不命中的记录直接跳过。

6) 用户实测「说一半被掐掉了」= 5-4 有效但发得晚。上游 poll_latest_ask
   固定 1s 轮询，这里把间隔缩到 0.3s（XIAOGPT_POLL_INTERVAL 可调），
   让停止指令早约 0.7s 发出；polling_event.wait() 的位置保持不变，
   否则主循环正在播回答时发出的停止指令会误杀自己的音频。

7) 词干表补 L05C 第 4 套实测话术「这个问题把我难住了」及更通用的
   「把我难住了」；仍不放宽到「难住了」，以免误伤「难住了不少科学家」。

8) 连续对话关键词别名：上游用 `query == config.start_conversation` 精确
   相等，用户说「开始连续对话」或 ASR 把「持续」听成「连续」时整条会被
   跳过、只剩小爱自己回「暂不支持该功能」。patch `_get_last_query` 把
   「开始/开启 + 连续/持续对话」归一化到配置值，「结束/关闭」同理。

9) 词干表补第 5 套话术「对不起，我还在学习中」→ `我还在学习中`。

10) 可选快通道 `XIAOGPT_DUCK_VOLUME=1`（**默认关闭**）：日志证实 5-4
    已发得很早，剩下的延迟是 api.io.mi.com 云端落地 1~2s 的硬下限。
    触发瞬间并发用 ubus `player_set_volume`（约 0.25s）压到设备最小
    音量 5，2.4s 后按原值精确恢复，盖住漏出的半句；try/finally 兜底，
    播放自己的回答前会确认音量已恢复，避免回答开头变小声。

11) edge-tts 改回**直连**（start.sh 默认不再设 XIAOGPT_TTS_PROXY）。
    A/B 实测（20 次直连 / 12 次代理）：直连平均 1.97s、代理约 2.4s，
    直连快约 0.4s；但直连 20 次里有 1 次 `NoAudioReceived`（约 5%）。
    所以 `make_audio_file` 加最多 3 次重试、间隔 0.3s，失败才抛出；
    代价只是偶发时多几百毫秒，换来「问了就一定有声音」。
    若要临时回代理：`XIAOGPT_TTS_PROXY=http://127.0.0.1:7890 ./start.sh`。

12) 修「自己发的 5-4 指令回声挤掉用户真问题」：云端 `LATEST_ASK_API`
    默认 `limit=2` 且上游只取 `records[0]`，而「停止播放 / 小爱同学」
    会被小米记成用户说的话、时间戳比用户真话还新（实测同一秒内
    用户「开始持续对话」后被两条回声紧跟着覆盖）。故把 limit 提到 10，
    并重写 `_get_last_query`：跳过 `_OWN_DIRECTIVES` 回声、取最新一条
    有效记录、把 `last_timestamp` 推进到本批最大时间戳，避免重复处理。

13) v4.6（2026-12-01）：对话历史 36 小时无人提问即清空（XIAOGPT_HISTORY_TTL
    秒可调）；「更改提示词」改为在基础提示词后追加而非覆盖；回答清洗不再
    把空格换成 "--"（edge-tts 下中英混排会念怪）；start.sh 固定镜像标签。
    同日补：问题里任意位置含「为什么/怎么/什么是」等疑问词即触发接管（XIAOGPT_QUERY_TRIGGERS
    逗号分隔可调），与「请问」不同，它保留在问题里一起发给模型。
    12-02 补：edge-tts 单次合成限时 15s（XIAOGPT_TTS_TIMEOUT），防止
    websocket 卡死拖住主循环。
    12-02 补：语义兜底。触发规则都没命中、小爱回答 ≤60 字时，让模型判断
    小爱是不是「答不上/不支持」，是就接管（XIAOGPT_SEMANTIC_FALLBACK=0 关）。

播放/防循环沿用 v2~v3 已验证做法：stream:false 整段单音频、URL 一次性
（重拉只给内存静音 WAV，不用 404 避免重试风暴）、按时长定时清场。
代理注入、start.sh 唯一入口、mihomo 隔离配置均不变。
"""
import asyncio
import io
import json
import os
import socket
import sys
import time
import wave

sys.path.insert(0, "/app")
import edge_tts

# ---------- edge-tts 代理注入 ----------
_proxy = os.environ.get("XIAOGPT_TTS_PROXY") or None
if _proxy:
    try:
        from urllib.parse import urlparse
        _u = urlparse(_proxy)
        with socket.create_connection((_u.hostname, _u.port or 80), timeout=1.5):
            pass
        _orig_init = edge_tts.Communicate.__init__

        def _init(self, *args, **kwargs):
            kwargs.setdefault("proxy", _proxy)
            return _orig_init(self, *args, **kwargs)

        edge_tts.Communicate.__init__ = _init
        print("edge-tts proxy enabled:", _proxy, flush=True)
    except Exception as e:
        print("proxy unreachable, edge-tts falls back to direct:", e, flush=True)

# ---------- 修复 UA：让 api.io.mi.com 的 MIoT 指令通道可用 ----------
import miservice.miioservice as _miioservice
from miservice import miio_command


def _android_ua():
    devid = ""
    try:
        devid = (json.load(open("/config/.mi.token", encoding="utf-8"))
                 .get("deviceId") or "")
    except Exception:
        pass
    if not devid:
        devid = "8816080"
    return ("Android-7.1.1-1.0.0-ONEPLUS A3010-136-%s "
            "APP/xiaomi.smarthome APPV/62830" % devid)


_miioservice.UA_MIIO = _android_ua()
print("[L05C] miio UA patched", flush=True)

import xiaogpt.xiaogpt as _xg
from xiaogpt.xiaogpt import MiGPT
import xiaogpt.tts.file as _tts_file
from xiaogpt.tts.file import TetosFileTTS

_WAKEUP_WORD = getattr(_xg, "WAKEUP_KEYWORD", "小爱同学")

# ---------- 内存静音 WAV（重复取流回落，不用 404） ----------
def _make_silence(seconds=12, rate=8000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * (rate * seconds))
    return buf.getvalue()


_SILENT_WAV = _make_silence()

_OrigHandler = _tts_file.HTTPRequestHandler


class _OneShotHandler(_OrigHandler):
    _seen = set()

    def _serve_silence(self):
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(_SILENT_WAV)))
        self.end_headers()
        try:
            self.wfile.write(_SILENT_WAV)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        key = self.path.split("?", 1)[0]
        if key in _OneShotHandler._seen:
            self._serve_silence()
            return
        _OneShotHandler._seen.add(key)
        return super().do_GET()


_tts_file.HTTPRequestHandler = _OneShotHandler

# ---------- 常量与全局状态 ----------
_EMPTY = json.dumps({
    "payload": {
        "audio_type": "",
        "audio_items": [],
        "list_params": {"listId": "-1", "loadmore_offset": 0,
                        "origin": "xiaowei", "type": "MUSIC"},
    },
    "play_behavior": "REPLACE_ALL",
}, ensure_ascii=False)

_STOP_TEXT = "5-4 停止播放 #0"     # #0 = 静默执行，不让音箱出声回应
_STOP_SETTLE = 2.5                  # 云端停止指令落地所需时间
_STOP_MIN_GAP = 1.5                # poll 与 run_forever 会各调一次，去重
_stop_sent = 0.0
_stop_deadline = 0.0

# 自己发出的 5-4 文本指令会被小米当成用户说的话记进对话记录。
# 持续对话模式下若不排除，会「AI 答完 -> 发停止 -> 新 record -> 又答」自激。
_OWN_DIRECTIVES = {"停止播放", _WAKEUP_WORD}

_REPLY_TRIGGER = os.getenv("XIAOGPT_REPLY_TRIGGER", "1").strip().lower() not in ("0", "false", "no", "")
# 词干：都在回答开头 16 字内；「我暂时还回答不上」同时覆盖
# 「这个…」「这个问题…」两种变体
_REPLY_STEMS = tuple(
    x.strip() for x in os.getenv(
        "XIAOGPT_REPLY_TRIGGERS",
        "被你问住了,这可把我难住了,这个问题把我难住了,把我难住了,"
        "被难住了,我暂时还回答不上,我还在学习中",
    ).split(",") if x.strip()
)
_PREFIX_WINDOW = 16
_MAX_ANSWER_LEN = 40                # 长回答一律放行，避免抢走正常讲解
# 上游固定 1s 轮询，record 最坏晚 1s 才被发现，5-4 停止指令就晚发 1s。
# 缩到 0.3s 能早约 0.7s 开枪；可用 XIAOGPT_POLL_INTERVAL 调整。
_POLL_INTERVAL = max(0.1, float(os.getenv("XIAOGPT_POLL_INTERVAL", "0.3")))
# 可选快通道：5-4 走 api.io.mi.com 有 1~2s 云端落地延迟，前半句会漏出来；
# player_set_volume 走 api2.mina.mi.com/remote/ubus 约 0.25s，可在触发瞬间
# 把设备压到最小音量 5、2.4s 后按原值精确恢复。默认关闭，不碰正常使用。
_DUCK = os.getenv("XIAOGPT_DUCK_VOLUME", "0").strip().lower() not in ("0", "false", "no", "")
_DUCK_VOLUME = 5
_DUCK_HOLD = 2.4
_duck_state = {"orig": None, "task": None}


async def _ubus(mina, did, method, message):
    try:
        await mina.ubus_request(did, method, "mediaplayer", message)
    except Exception as e:
        print("[L05C] ubus err:", e, flush=True)


async def _status(mina, did):
    try:
        info = await mina.player_get_status(did)
        return (info or {}).get("status")
    except Exception:
        return None


async def _clear(mina, did, max_rounds=3):
    """按需清场：一轮就够时不发第二轮，尽量少打扰设备。"""
    for i in range(max_rounds):
        await _ubus(mina, did, "player_play_music",
                    {"startaudioid": "", "music": _EMPTY})
        await _ubus(mina, did, "player_play_operation",
                    {"action": "stop", "media": "app_ios"})
        await _ubus(mina, did, "player_play_operation",
                    {"action": "pause", "media": "app_ios"})
        await asyncio.sleep(0.35)
        if await _status(mina, did) == 2:
            return
        if i + 1 < max_rounds:
            await asyncio.sleep(0.2)


async def _duck_cycle(self):
    """独立于 5-4 的快通道：立刻压低音量，固定 2.4s 后按原值恢复。

    用 try/finally 兜底，即使 LLM 失败、没走到回答播放也会恢复；被新一轮
    触发取消时不恢复，由新任务沿用最初的原音量继续负责恢复。
    """
    mina, did = self.mina_service, self.device_id
    st = _duck_state
    cancelled = False
    try:
        info = await mina.player_get_status(did)
        orig = (info or {}).get("volume")
        if not isinstance(orig, int):
            return
        if st["orig"] is None:
            st["orig"] = orig
        await mina.player_set_volume(did, _DUCK_VOLUME)
        print("[L05C] volume ducked %s -> %s" % (st["orig"], _DUCK_VOLUME), flush=True)
        await asyncio.sleep(_DUCK_HOLD)
    except asyncio.CancelledError:
        cancelled = True
    except Exception as e:
        print("[L05C] duck failed:", e, flush=True)
    finally:
        if not cancelled and st["orig"] is not None:
            try:
                await mina.player_set_volume(did, st["orig"])
                print("[L05C] volume restored ->", st["orig"], flush=True)
            except Exception as e:
                print("[L05C] restore volume failed:", e, flush=True)
            st["orig"] = None


async def _ensure_volume_restored():
    """播放自己的回答前必须确认音量已恢复，否则回答开头会很小声。"""
    t = _duck_state.get("task")
    if t and not t.done():
        try:
            await asyncio.wait_for(asyncio.shield(t), timeout=1.5)
        except Exception:
            pass


def _mi_did(self):
    did = str(getattr(self.config, "mi_did", "") or "")
    if did:
        return did
    try:
        import yaml
        return str(yaml.safe_load(open("/config/config.yaml", encoding="utf-8"))
                   .get("mi_did") or "")
    except Exception:
        return ""


# ---------- 掐断小爱原生回答 ----------
async def _shield(self):
    """判定命中后立刻发一条 5-4 停止播放（记录比声音先到）。

    不推静音 URL —— L05C 会把它排到原生回答后面，起不到抢占作用。
    """
    global _stop_sent, _stop_deadline
    now = time.monotonic()
    if now - _stop_sent < _STOP_MIN_GAP:
        return
    _stop_sent = now
    # 快通道并发跑，不 await —— 否则会把本来就要走云端的 5-4 再推迟 0.5s
    if _DUCK:
        t = _duck_state.get("task")
        if t and not t.done():
            t.cancel()
        _duck_state["task"] = asyncio.create_task(_duck_cycle(self))
    try:
        r = await miio_command(self.miio_service, _mi_did(self), _STOP_TEXT)
        _stop_deadline = time.monotonic()
        print("[L05C] stop directive ->", r, flush=True)
    except Exception as e:
        print("[L05C] stop directive failed:", e, flush=True)


MiGPT.stop_if_xiaoai_is_playing = _shield

# ---------- 连续对话：修正唤醒指令的参数类型 ----------
_orig_wakeup = MiGPT.wakeup_xiaoai


async def _wakeup(self):
    # 上游写的是 " 0"（字符串），而 siid5-aiid4 的第二入参是整数（是否静默）。
    # miservice 只对 "#" 前缀做类型转换，#0 才是静默执行，不会多一句「在」。
    cmd = getattr(self.config, "wakeup_command", "5-4") or "5-4"
    try:
        return await miio_command(self.miio_service, _mi_did(self),
                                  "%s %s #0" % (cmd, _WAKEUP_WORD))
    except Exception as e:
        print("[L05C] wakeup failed, fallback:", e, flush=True)
        return await _orig_wakeup(self)


MiGPT.wakeup_xiaoai = _wakeup


async def _do_tts(self, value):
    # 不播「正在问…请耐心等待」：那是又一次原生 TTS，且我们不需要提示音
    return


MiGPT.do_tts = _do_tts

# ---------- 被回复触发：开头窗口内词干匹配 ----------
_orig_need_ask_gpt = MiGPT.need_ask_gpt

# 额外的触发词：问题里任意位置出现即接管，且**不从问题里剥掉**。
# 不能放进 config.keyword —— 上游会 re.sub 掉 keyword 前缀，
# 「为什么天空是蓝的」就只剩「天空是蓝的」发给模型。
_QUERY_TRIGGERS = tuple(
    x.strip() for x in os.getenv(
        "XIAOGPT_QUERY_TRIGGERS",
        # 不放「是什么」：会抢走「这是什么歌」这类听歌识曲
        "为什么,为啥,怎么,咋,如何,什么是,什么叫,啥是,啥叫,有什么区别",
    ).split(",")
    if x.strip()
)


def _need_ask_gpt(self, record):
    if not record:
        return False
    q = (record.get("query") or "").strip()
    if q in _OWN_DIRECTIVES:
        return False          # 自己发的指令回声，持续对话里不能自激
    if record.get("_l05c_fallback"):
        return True           # 语义兜底已判定「小爱答不上」
    if _orig_need_ask_gpt(self, record):
        return True
    if any(t in q for t in _QUERY_TRIGGERS):
        return True
    if not _REPLY_TRIGGER:
        return False
    try:
        answers = record.get("answers") or []
        first = answers[0]
        if not isinstance(first, dict):
            return False
        text = ((first.get("tts") or {}).get("text") or "").strip()
        if not text or len(text) > _MAX_ANSWER_LEN:
            return False
        head = text[:_PREFIX_WINDOW]
        return any(stem in head for stem in _REPLY_STEMS)
    except Exception:
        return False


MiGPT.need_ask_gpt = _need_ask_gpt

# ---------- 语义兜底：关键词都没命中时，让模型判断小爱是不是「答不上」 ----------
# 词干表永远补不全（如「抱歉，我暂时还不支持这个功能」）。规则全没命中、
# 小爱的回答又不长时，把它的回答发给模型做二分类，判为「答不上」就接管。
# 判定在 poll 循环里做，期间小爱已在说话，停止会比关键词命中晚约 1s。
_FALLBACK = os.getenv("XIAOGPT_SEMANTIC_FALLBACK", "1").strip().lower() not in ("0", "false", "no", "")
_FALLBACK_MAX_LEN = 60              # 太长的回答基本是正常讲解，不判
_FALLBACK_TIMEOUT = 3.0             # 判定超时按「不接管」处理
_judge_cache = {}
_JUDGE_PROMPT = (
    "下面是智能音箱「小爱」对用户的回复。判断小爱是不是在表示自己答不上、"
    "听不懂、不会、不支持、没有这个功能、没找到，或者在敷衍回避问题。"
    "只输出一个字：是 或 否。\n用户：%s\n小爱：%s"
)


def _xiaoai_answer(record):
    try:
        first = (record.get("answers") or [])[0]
        return ((first.get("tts") or {}).get("text") or "").strip()
    except Exception:
        return ""


def _fallback_candidate(self, record):
    q = (record.get("query") or "").strip()
    if not q or q in _OWN_DIRECTIVES:
        return False
    if q in (self.config.start_conversation, self.config.end_conversation):
        return False
    if self.need_change_prompt(record) or self.need_ask_gpt(record):
        return False
    a = _xiaoai_answer(record)
    return bool(a) and len(a) <= _FALLBACK_MAX_LEN


async def _judge_unsupported(self, record):
    q = (record.get("query") or "").strip()
    a = _xiaoai_answer(record)
    if a in _judge_cache:
        hit = _judge_cache[a]
    else:
        t = time.perf_counter()
        try:
            import republic
            r = await asyncio.wait_for(self.chatbot.model.chat(
                [republic.user(_JUDGE_PROMPT % (q, a))],
                max_tokens=4, temperature=0,
                extra_body={"enable_thinking": False, "enable_search": False},
            ), timeout=_FALLBACK_TIMEOUT)
            hit = "是" in (r.text or "")
            _judge_cache[a] = hit
        except Exception as e:
            print("[L05C] fallback judge failed:", type(e).__name__, e, flush=True)
            return False
        print("[L05C] fallback judge %.2fs" % (time.perf_counter() - t), flush=True)
    print("[L05C] fallback judge -> %s | %s" % ("接管" if hit else "放行", a[:40]), flush=True)
    return hit

# ---------- 连续对话关键词别名 ----------
# 上游是 `query == self.config.start_conversation` 精确相等；用户说
# 「开始连续对话」或设备 ASR 把「持续」听成「连续」时整条会被跳过，
# 只剩小爱自己回「抱歉，目前暂不支持该功能」。
_orig_get_last_query = MiGPT._get_last_query


def _normalize_query(self, q):
    start = self.config.start_conversation
    end = self.config.end_conversation
    if q == start or q == end:
        return q
    if any(w in q for w in ("连续对话", "持续对话", "连续聊天", "持续聊天")):
        if any(w in q for w in ("开始", "开启", "进入")):
            return start
        if any(w in q for w in ("结束", "关闭", "退出", "停止")):
            return end
    return q


# 云端只给 2 条，指令回声会把用户真问题挤掉
_xg.LATEST_ASK_API = _xg.LATEST_ASK_API.replace("limit=2", "limit=10")


def _get_last_query(self, data):
    """取最新一条「非自己指令回声」的记录，并推进时间戳到本批最大值。

    上游实现只取 records[0] 就直接 put 进 queue；我们自己发的
    `5-4 停止播放` / `5-4 小爱同学` 会被小米记成用户说的话，时间戳
    往往比用户真问题还新，于是用户刚说的话可能永远进不了 queue。
    """
    d = data.get("data")
    if not d:
        return None
    try:
        records = json.loads(d).get("records") or []
    except Exception:
        return None
    if not records:
        return None
    max_ts = max((x.get("time") or 0) for x in records)
    target = None
    for x in records:  # 云端按 time 倒序返回
        if (x.get("query") or "").strip() in _OWN_DIRECTIVES:
            continue
        target = x
        break
    if target is None:
        if max_ts > self.last_timestamp:
            self.last_timestamp = max_ts
        return None
    ts = target.get("time") or 0
    if ts <= self.last_timestamp:
        return None
    target["query"] = _normalize_query(self, (target.get("query") or "").strip())
    if _FALLBACK and _fallback_candidate(self, target):
        # 先不进 queue：交给 poll 循环异步做语义判定，判定为「答不上」才入队
        target["_l05c_pending"] = True
        self.last_timestamp = max(max_ts, ts)
        return target
    try:
        self.last_record.put_nowait(target)
    except asyncio.QueueFull:
        pass
    self.last_timestamp = max(max_ts, ts)
    return target


MiGPT._get_last_query = _get_last_query

# ---------- 更早拿到对话记录，让停止指令尽早发出 ----------
async def _poll_latest_ask(self):
    """只把上游的 1s 轮询间隔缩到 0.3s，其余逻辑原样保留。

    polling_event.wait() 的位置必须保持不变：主循环正在播千问回答时 poll
    会暂停，否则此刻发出的停止指令会把自己的音频一起掐掉。
    """
    from aiohttp import ClientSession
    async with ClientSession() as session:
        session._cookie_jar = self.cookie_jar
        while True:
            new_record = await self.get_latest_ask_from_xiaoai(session)
            start = time.perf_counter()
            await self.polling_event.wait()
            if new_record and new_record.pop("_l05c_pending", False):
                if await _judge_unsupported(self, new_record):
                    new_record["_l05c_fallback"] = True
                    try:
                        self.last_record.put_nowait(new_record)
                    except asyncio.QueueFull:
                        pass
                else:
                    new_record = None
            if (
                self.config.mute_xiaoai
                and new_record
                and self.need_ask_gpt(new_record)
            ):
                await self.stop_if_xiaoai_is_playing()
            d = time.perf_counter() - start
            if d < _POLL_INTERVAL:
                await asyncio.sleep(_POLL_INTERVAL - d)


MiGPT.poll_latest_ask = _poll_latest_ask

# ---------- 播放：整段一次 + 定时清场 ----------
def _cleanup_audio(self):
    try:
        d = self.dirname.name
        for name in os.listdir(d):
            if name.endswith((".mp3", ".wav")):
                os.remove(os.path.join(d, name))
    except Exception as e:
        print("[L05C] cleanup audio failed:", e, flush=True)


_TTS_TIMEOUT = float(os.getenv("XIAOGPT_TTS_TIMEOUT", "15"))


async def _synthesize(self, lang, text_stream):
    # 等云端停止指令彻底落地，避免迟到的停止命令误杀自己的音频
    wait = (_STOP_SETTLE - (time.monotonic() - _stop_deadline)) if _stop_deadline else 0
    if wait > 0:
        print("[L05C] wait %.2fs for stop directive to settle" % wait, flush=True)
        await asyncio.sleep(wait)
    if _DUCK:
        await _ensure_volume_restored()
    _OneShotHandler._seen.clear()
    try:
        parts = [t async for t in text_stream]
        text = "".join(parts).strip()
        if not text:
            print("[L05C] empty answer, skip", flush=True)
            return
        path, duration = None, 0
        # 直连偶发 NoAudioReceived（实测约 5%），重试即可恢复；
        # 三次都失败才抛出，避免「问了没声音」。
        # 每次合成限时：2026-12-02 实测 edge-tts websocket 卡在 receive 9 小时
        # 不返回（自带 receive_timeout 没生效），主循环挂住、轮询也停了，
        # 之后所有提问都被忽略。超时按失败处理，走下面的重试。
        for _attempt in range(3):
            try:
                path, duration = await asyncio.wait_for(
                    self.make_audio_file(lang, text), timeout=_TTS_TIMEOUT)
                break
            except Exception as e:
                if _attempt == 2:
                    raise
                print("[L05C] tts retry %d: %s"
                      % (_attempt + 1, type(e).__name__), flush=True)
                await asyncio.sleep(0.3)
        url = "http://%s:%s/%s" % (self.hostname, self.port, path.name)
        print("[L05C] tts ready: %.2fs %s" % (duration, url), flush=True)
        await self.mina_service.play_by_url(self.device_id, url, _type=1)
        # 不用 status 轮询：L05C 播完 status 恒为 1，原生实现会卡死
        await asyncio.sleep(max(0.5, float(duration)) + 0.3)
    finally:
        await _clear(self.mina_service, self.device_id)
        _cleanup_audio(self)
        print("[L05C] played once, playlist cleared", flush=True)


TetosFileTTS.synthesize = _synthesize

# ---------- 对话历史过期 ----------
# 上游 Chatbot 永久保留最近 5 轮，隔天的新问题也会带着旧上下文。
# 距上一次提问超过 XIAOGPT_HISTORY_TTL 秒（默认 36 小时）就清空历史。
from xiaogpt.bot import Chatbot as _Chatbot

_HISTORY_TTL = float(os.getenv("XIAOGPT_HISTORY_TTL", str(36 * 3600)))
_orig_bot_ask = _Chatbot.ask
_orig_bot_ask_stream = _Chatbot.ask_stream


def _expire_history(self):
    now = time.monotonic()
    last = getattr(self, "_last_ask_at", None)
    if last is not None and now - last > _HISTORY_TTL and self.history:
        print("[L05C] history expired after %.1fh, cleared"
              % ((now - last) / 3600), flush=True)
        self.history.clear()
    self._last_ask_at = now


async def _bot_ask(self, query, **options):
    _expire_history(self)
    return await _orig_bot_ask(self, query, **options)


async def _bot_ask_stream(self, query, **options):
    _expire_history(self)
    async for x in _orig_bot_ask_stream(self, query, **options):
        yield x


_Chatbot.ask = _bot_ask
_Chatbot.ask_stream = _bot_ask_stream

# ---------- 「更改提示词」改为在基础提示词后追加 ----------
# 上游直接用「以下都 + 新内容」覆盖整个 prompt，口语化、字数限制等约束
# 会丢失到重启为止。这里保留启动时的基础 prompt，只替换追加的那一段。
import re as _re

_base_prompt = {"v": None}


def _change_prompt(self, new_prompt):
    if _base_prompt["v"] is None:
        _base_prompt["v"] = self.config.prompt
    kws = "|".join(_re.escape(k) for k in self.config.change_prompt_keyword)
    extra = _re.sub(rf"^({kws})", "", new_prompt).strip(" ，,。")
    base = _base_prompt["v"]
    self.config.prompt = "%s。另外：%s" % (base.rstrip("。"), extra) if extra else base
    print("[L05C] prompt ->", self.config.prompt, flush=True)


MiGPT._change_prompt = _change_prompt

# ---------- 回答清洗：不再把空格替换成 "--" ----------
# 上游为 mi TTS 命令行参数把空格换成 "--"；这里走 edge-tts 合成，
# 中英混排（如 "AI 素养"）会被念出怪音，故保留空格，其余规则照旧。
def _normalize(message):
    message = message.strip()
    message = message.replace("\n", "，")
    message = message.replace('"', "，")
    message = message.replace("*", "")
    return message


MiGPT._normalize = staticmethod(_normalize)

if __name__ == "__main__":
    from xiaogpt.cli import main
    sys.argv = ["xiaogpt"] + sys.argv[1:]
    main()
