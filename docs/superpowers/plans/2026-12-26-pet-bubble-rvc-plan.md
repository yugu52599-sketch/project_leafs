# 桌宠气泡 / 现代交互 / 缩放 / RVC 语音接入 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 角色说话时头顶出现纸面气泡；角色本体可拖、悬停出胶囊、右键菜单、空白穿透、位置+大小记忆、滚轮缩放；新增 `rvc` 语音引擎（edge-tts 基础语音 → 本地 RVC 推理服务换音色）。

**Architecture:** 交互事件走页面 JS（`ui/live2d.html`）→ `QWebChannel` 桥（`_LeafBridge`）→ `Qt` 窗口控制。气泡/胶囊都是页面 DOM；空白穿透由 `_ClickThroughWatcher` 按页面回报的命中矩形切换 `WS_EX_TRANSPARENT`。RVC 侧：`src/rvc_tts.py`（`RVCSpeaker`，`synthesize(text)` 接口同 GPT-SoVITS）→ `src/rvc_server.py`（在 RVC 仓库的 py3.12 venv 里跑，复用其 `Config`/`VC`）→ `TTSManager` 按需拉起/闲置停止。

**Tech Stack:** Python 3.14 `.venv`（主程序）+ Python 3.12 `RVC/.venv`（RVC 服务）；PySide6 6.11（`QWebEngineView` + `QWebChannel`）；edge-tts；numpy/soundfile/requests；stdlib `unittest`。

**Spec:** `docs/superpowers/specs/2026-12-26-pet-bubble-rvc-design.md`（含追加的 §5.8 缩放）。交互预览参考（已验证、本地 gitignored）：`docs/mockups/pet-interaction-mockup.html`。

## Global Constraints

- 视觉沿用「纸与庭院」色板 `ui_theme.COLORS`（paper_raised `#FBF9F2`、border `#DAD3C2`、ink `#2B2A26`、muted `#8B8778`、hover `#EDE7D7`、line `#E3DCCB`、menu_border `#CFC8B6`、accent 取角色 `accentColor`）；常态零常驻 UI。
- 所有页面内交互必须经 `QWebChannel`（页面 JS 监听 → `leaf.*`）；删除 Qt 层 WebView 鼠标覆写（`_DragWebView`/`_DragHandle`）。
- 空白穿透：Windows `WS_EX_TRANSPARENT(0x20)` + 保持 `WS_EX_LAYERED(0x80000)`，50ms 轮询 `QCursor.pos()` 对比命中矩形；拖动期间/输入条打开/页面未上报矩形时保持整窗可交互；非 Windows 或 `PET_CLICK_THROUGH=false` 时禁用。
- 缩放范围 `0.6–1.8`，底边中点锚定；与位置一起存 `runtime/pet_window.json`。
- RVC 官方仓库 `RVC-Project/Retrieval-based-Voice-Conversion-WebUI`（py3.12 x64），`torch==2.7.1+cu118`、`torchaudio==2.7.1+cu118`（`--index-url https://download.pytorch.org/whl/cu118`）+ `RVC/requirments_cu118_py312.txt`；`RVC/` 与 `characters/*/rvc/` 进 `.gitignore` 且被 `scripts/prepare_share.py` 排除；模型/索引文件名只用 ASCII。
- 基础语音只走 edge-tts（配置键 `EDGE_TTS_*`）；`TTS_PROVIDER` choices `("rvc","gpt_sovits","pyttsx3")` 默认 `rvc`；GPT-SoVITS 代码与行为保持可用。
- 不改 `presets/`、角色卡、`world_book_mygo_mujica.json` 里的人设文本（含破甲/meta 段原文）；不在 git/分享包里放任何 API key、模型权重、音频素材。
- 测试：stdlib `unittest`，`.venv\Scripts\python.exe -m unittest discover -s tests` 现有 234 个测试保持全绿；并行子代理最多 2 个。

## Review Focus

- **模型加载失败 / 页面没有桥（`qt` 未定义）**：`live2d.html` 不能抛错；没有模型时命中盒退化为槽位 70% 宽底部对齐；页面永远不上报非空命中矩形时整窗保持可交互（不锁死）。→ 任务 1（`should_be_click_through` 的 `has_rects=False`）与任务 11 的 JS 守卫。
- **RVC 模型缺失/损坏/v1-v2 不匹配、服务 500**：`RVCSpeaker.synthesize` 必须抛 `RuntimeError`，`VoicePipeline` 打印 `[TTS] 合成失败` 并继续显示文字（气泡照常）；`TTSManager.speaker_for` 对没有 `rvc` 段的 voice 返回 `None`（只文字）。→ 任务 5、7。
- **edge-tts 断网/超时/返回空音频**：合成失败不得崩溃或卡死管线；`_edge_synthesize` 返回空要抛错。→ 任务 5。
- **长回复（>160 字）、快速打断/新 `text_id` 连发、闲时计时与悬停暂停**：旧计时器不得污染新气泡（预览里踩过的 stale-interval bug：计时器绑定 `RT[id]` 对象身份，失效即自清）。→ 任务 11。
- **多显示器/分辨率变化后的存档位置与缩放**：屏幕外的存档位置要钳回屏内；缩放后底边中点不动；`L2D_WINDOW_X/Y` 显式配置优先于存档。→ 任务 1、12。
- **穿透边缘与重载**：光标停在命中区时页面重载 → 命中矩形清空并重新上报，期间保持可交互；拖动中指针移出窗口仍能继续拖（pointer capture + `movementX`）。→ 任务 12 验收、任务 14 真机冒烟。

---

### Task 1: `ui_protocol` 纯函数（气泡停留 / 胶囊按钮 / 命中矩形 / 穿透判定 / 拖拽步进 / 缩放与窗口存档）

**Files:**
- Modify: `src/ui_protocol.py`
- Test: `tests/test_ui_protocol.py`（新建）
- Modify: `tests/test_desktop_ui_actions.py`（`menu_actions` 顺序变了）

**Interfaces:**
- Produces（后续任务直接使用）:
  - `bubble_linger_ms(text: str) -> int`
  - `pill_buttons(chatting: bool, char_count: int) -> list[tuple[str, bool]]`
  - `menu_actions(state: dict) -> list[str]`（新增 `zoom_in`、`zoom_out` 在 `agent` 之后）
  - `parse_hit_rects(raw: str) -> list[tuple[float, float, float, float]]`
  - `point_in_rects(x: float, y: float, rects) -> bool`
  - `should_be_click_through(*, cursor, win_origin, rects, has_rects, dragging, input_open, enabled) -> bool`
  - `step_drag(accum: tuple[float, float], dx: float, dy: float) -> tuple[int, int, tuple[float, float]]`
  - `clamp_scale(scale) -> float`（`[0.6, 1.8]`，非法 → `1.0`）
  - `scaled_window_size(base: tuple[int, int], scale: float) -> tuple[int, int]`
  - `anchored_origin(origin: tuple[int, int], old_size: tuple[int, int], new_size: tuple[int, int]) -> tuple[int, int]`
  - `parse_window_state(raw: str) -> dict` → `{"pos": (x, y) | None, "scale": float | None}`
  - `format_window_state(x: int, y: int, scale: float) -> str` → `{"main": [x, y], "scale": 1.25}`
  - `resolve_window_origin(configured, saved, size, screens) -> tuple[int, int]`

- [ ] **Step 1: 写失败测试** `tests/test_ui_protocol.py`

```python
import unittest

from src import ui_protocol as p


class BubbleLingerTests(unittest.TestCase):
    def test_clamped(self):
        self.assertEqual(p.bubble_linger_ms(""), 8000)
        self.assertEqual(p.bubble_linger_ms("短句"), 8000)
        self.assertEqual(p.bubble_linger_ms("字" * 100), 15000)
        self.assertEqual(p.bubble_linger_ms("字" * 400), 30000)


class PillButtonsTests(unittest.TestCase):
    def test_single_character_disables_group_chat(self):
        self.assertEqual(
            p.pill_buttons(chatting=False, char_count=1),
            [("text_input", True), ("agent", True), ("group_chat", False), ("menu", True)],
        )

    def test_two_characters_enable_group_chat(self):
        self.assertEqual(p.pill_buttons(False, 2)[2], ("group_chat", True))

    def test_chatting_switches_to_stop_chat(self):
        self.assertEqual(p.pill_buttons(True, 2)[2], ("stop_chat", True))
        self.assertEqual(p.pill_buttons(True, 1)[2], ("stop_chat", True))


class HitRectTests(unittest.TestCase):
    def test_parse_hit_rects_skips_malformed(self):
        raw = '[[10,20,30,40],[0,0,5,5],[1,"x",2,3],[4,5]]'
        self.assertEqual(p.parse_hit_rects(raw), [(10.0, 20.0, 30.0, 40.0), (0.0, 0.0, 5.0, 5.0)])
        self.assertEqual(p.parse_hit_rects("not json"), [])
        self.assertEqual(p.parse_hit_rects(""), [])
        self.assertEqual(p.parse_hit_rects('{"a":1}'), [])

    def test_point_in_rects_inclusive_edges(self):
        rects = [(10.0, 10.0, 100.0, 50.0)]
        self.assertTrue(p.point_in_rects(10, 10, rects))
        self.assertTrue(p.point_in_rects(109, 59, rects))
        self.assertFalse(p.point_in_rects(110.5, 20, rects))
        self.assertFalse(p.point_in_rects(0, 0, []))


class ClickThroughTests(unittest.TestCase):
    def _kw(self, **over):
        base = dict(
            cursor=(300, 300), win_origin=(100, 100), rects=[(0.0, 0.0, 80.0, 120.0)],
            has_rects=True, dragging=False, input_open=False, enabled=True,
        )
        base.update(over)
        return base

    def test_outside_is_click_through(self):
        self.assertTrue(p.should_be_click_through(**self._kw()))

    def test_inside_is_interactive(self):
        self.assertFalse(p.should_be_click_through(**self._kw(cursor=(150, 150))))

    def test_no_rects_yet_stays_interactive(self):
        self.assertFalse(p.should_be_click_through(**self._kw(has_rects=False)))

    def test_dragging_input_open_disabled_lock_interactive(self):
        self.assertFalse(p.should_be_click_through(**self._kw(dragging=True)))
        self.assertFalse(p.should_be_click_through(**self._kw(input_open=True)))
        self.assertFalse(p.should_be_click_through(**self._kw(enabled=False)))


class DragStepTests(unittest.TestCase):
    def test_carries_fractional_remainder(self):
        ix, iy, acc = p.step_drag((0.0, 0.0), 0.4, -0.4)
        self.assertEqual((ix, iy), (0, 0))
        self.assertAlmostEqual(acc[0], 0.4)
        self.assertAlmostEqual(acc[1], -0.4)
        ix, iy, acc = p.step_drag(acc, 0.4, -0.4)
        self.assertEqual((ix, iy), (1, -1))
        self.assertAlmostEqual(acc[0], -0.2)
        self.assertAlmostEqual(acc[1], 0.2)


class ScaleAndWindowStateTests(unittest.TestCase):
    def test_clamp_scale(self):
        self.assertEqual(p.clamp_scale(0.2), 0.6)
        self.assertEqual(p.clamp_scale(3.0), 1.8)
        self.assertEqual(p.clamp_scale(1.0), 1.0)
        self.assertEqual(p.clamp_scale("bad"), 1.0)
        self.assertEqual(p.clamp_scale(float("nan")), 1.0)

    def test_scaled_window_size(self):
        self.assertEqual(p.scaled_window_size((360, 500), 1.0), (360, 500))
        self.assertEqual(p.scaled_window_size((360, 500), 1.5), (540, 750))
        self.assertEqual(p.scaled_window_size((680, 500), 0.75), (510, 375))

    def test_anchored_origin_keeps_bottom_center(self):
        origin = p.anchored_origin((100, 200), (360, 500), (540, 750))
        self.assertEqual(origin, (10, -50))
        self.assertEqual(origin[0] + 540 // 2, 100 + 360 // 2)
        self.assertEqual(origin[1] + 750, 200 + 500)

    def test_format_and_parse_window_state(self):
        raw = p.format_window_state(12, 34, 1.25)
        self.assertEqual(p.parse_window_state(raw), {"pos": (12, 34), "scale": 1.25})
        self.assertEqual(p.parse_window_state('{"main": [5, 6]}'), {"pos": (5, 6), "scale": None})
        self.assertEqual(p.parse_window_state("not json"), {"pos": None, "scale": None})
        self.assertEqual(p.parse_window_state('{"main": ["x", 1], "scale": "big"}'), {"pos": None, "scale": None})

    def test_resolve_window_origin(self):
        screens = [(0, 0, 1920, 1080)]
        self.assertEqual(p.resolve_window_origin((10, 20), (500, 600), (360, 500), screens), (10, 20))
        self.assertEqual(p.resolve_window_origin((-1, -1), (500, 600), (360, 500), screens), (500, 600))
        self.assertEqual(p.resolve_window_origin((-1, -1), None, (360, 500), screens), (-1, -1))
        self.assertEqual(p.resolve_window_origin((-1, -1), (5000, 5000), (360, 500), screens), (1560, 580))
        self.assertEqual(p.resolve_window_origin((-1, -1), (-300, -200), (360, 500), screens), (0, 0))
        self.assertEqual(p.resolve_window_origin((-1, -1), (500, 600), (360, 500), []), (500, 600))


class MenuZoomActionsTests(unittest.TestCase):
    def test_zoom_actions_follow_agent(self):
        state = {"characters": {"a": {"status": "idle"}, "b": {"status": "idle"}}, "target": "a"}
        self.assertEqual(
            p.menu_actions(state)[:5], ["group_chat", "text_input", "agent", "zoom_in", "zoom_out"]
        )
```

同时把 `tests/test_desktop_ui_actions.py::test_default_multi_character` 的期望改为：
`["group_chat", "text_input", "agent", "zoom_in", "zoom_out", "detach", "settings", "toggle_awareness", "quit"]`。

- [ ] **Step 2: 跑测试确认失败**
  `.venv\Scripts\python.exe -m unittest tests.test_ui_protocol tests.test_desktop_ui_actions -v` → FAIL（`AttributeError`）与旧顺序不等。

- [ ] **Step 3: 实现**（`src/ui_protocol.py`）

要点：`bubble_linger_ms` 用 `max(8000, min(30000, len(text or "") * 150))`；`should_be_click_through` 先判 `not enabled or dragging or input_open or not has_rects → False`，再 `not point_in_rects(cursor[0]-win_origin[0], cursor[1]-win_origin[1], rects)`；`step_drag` 用 `ix = round(acc[0] + dx)`、余数 `acc[0]+dx-ix`（`round` 银行家舍入即可，测试值不受影响）；`clamp_scale` 用 `float(scale)` + `math.isnan` 检查，非法返回 1.0，再钳到 `[0.6, 1.8]`；`clamp_window_position`：窗口矩形与任一 screen 矩形有交集就原样返回，否则钳到 `screens[0]`（`x∈[sx, sx+sw-width]`，窗口比屏大时贴左上）；`resolve_window_origin`：`configured` 两值都 ≥0 → 原样；否则 `saved` 非空 → `clamp_window_position`；否则原样（`-1,-1` 由 `_CharWindow` 居中）。`menu_actions` 在 `agent` 之后追加 `zoom_in`、`zoom_out`。

- [ ] **Step 4: 跑测试通过**
  `.venv\Scripts\python.exe -m unittest tests.test_ui_protocol tests.test_desktop_ui_actions tests.test_desktop_ui_logic -v` → PASS。

- [ ] **Step 5: Commit** `git add src/ui_protocol.py tests/test_ui_protocol.py tests/test_desktop_ui_actions.py && git commit -m "feat(ui-protocol): bubble linger, hit-rects, click-through, drag step, pet scale helpers"`

---

### Task 2: 角色包 `VoiceConfig.rvc` 与三段 RVC 配置

**Files:**
- Modify: `src/characters.py:10-18, 80-98`
- Modify: `characters/mutsumi/character.json`（`mutsumi`、`mortis` 两个 voice 各加 `rvc` 段）
- Modify: `characters/sakiko/character.json`（`desktop.voices` 加一项 `sakiko`）
- Test: `tests/test_characters.py`

**Interfaces:**
- Produces: `VoiceConfig.rvc: dict | None`；`voice_configs()` 解析 `item["rvc"]`（仅 dict）。
- 约定路径：`characters/mutsumi/rvc/mutsumi.pth|mutsumi.index`、`characters/mutsumi/rvc/mortis.pth|mortis.index`、`characters/sakiko/rvc/sakiko.pth|sakiko.index`。`rvc` 形状见 spec §5.7.4；`base_tts` 统一先写 `{"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "pitch": "+0Hz", "volume": "+0%"}`（模型就绪后任务 14 再按听感调）。

- [ ] **Step 1: 写失败测试**（追加到 `tests/test_characters.py`）

```python
    def test_voice_configs_parses_rvc(self):
        desktop = {"voices": [
            {"id": "v1", "default": True, "rvc": {"model_path": "characters/a/rvc/v1.pth", "index_path": "", "base_tts": {"voice": "zh-CN-XiaoxiaoNeural"}}},
            {"id": "v2", "rvc": "bad"},
        ]}
        _write_char(self.dir, "a", desktop=desktop)
        voices = voice_configs(load_characters(self.dir)["a"])
        self.assertEqual(voices[0].rvc["model_path"], "characters/a/rvc/v1.pth")
        self.assertIsNone(voices[1].rvc)

    def test_real_project_rvc_voices(self):
        from src.characters import voice_keyword_map
        root = Path(__file__).resolve().parent.parent
        packs = load_characters(root / "characters")
        for v in voice_configs(packs["mutsumi"]):
            self.assertIsNotNone(v.rvc, v.id)
            self.assertTrue(v.rvc["model_path"].startswith("characters/mutsumi/rvc/"), v.id)
        sakiko = voice_configs(packs["sakiko"])
        self.assertEqual([v.id for v in sakiko], ["sakiko"])
        self.assertTrue(sakiko[0].default)
        self.assertEqual(sakiko[0].trigger_keywords, [])
        self.assertIsNotNone(sakiko[0].rvc)
        self.assertNotIn("sakiko", voice_keyword_map([packs["mutsumi"], packs["sakiko"]]))
```

- [ ] **Step 2: 跑测试确认失败** `... -m unittest tests.test_characters -v` → FAIL（`VoiceConfig` 无 `rvc`）。

- [ ] **Step 3: 实现**：`VoiceConfig` 加 `rvc: dict | None = None`；`voice_configs` 里 `rvc=item.get("rvc") if isinstance(item.get("rvc"), dict) else None`。`mutsumi/character.json` 两个 voice 的 `gpt_sovits` 后加 `rvc` 段（mortis 的 `model_path/index_path` 指 `characters/mutsumi/rvc/mortis.*`）；`sakiko/character.json` 的 `"voices": []` 换成只含 `sakiko` 一项的列表（`display_name: "祥子"`, `default: true`, `trigger_keywords: []`, `rvc` 指向 `characters/sakiko/rvc/sakiko.*`）。

- [ ] **Step 4: 跑测试通过** `... -m unittest tests.test_characters -v`。

- [ ] **Step 5: Commit** `git add src/characters.py characters/mutsumi/character.json characters/sakiko/character.json tests/test_characters.py && git commit -m "feat(characters): VoiceConfig.rvc + RVC voice configs for mutsumi/mortis/sakiko"`

---

### Task 3: 配置键（RVC / EDGE_TTS / PET_SCALE）

**Files:**
- Modify: `src/config_schema.py:44-64, 78-83`
- Modify: `src/config.py:9-68, 276-335`（`Settings` 字段 + `load_settings`）
- Modify: `.env.example`（键集合必须与 `SCHEMA` 完全相等，`tests/test_env_example.py` 强制）
- Modify: `.env`（本地、gitignored：`TTS_PROVIDER=rvc`、`EMOTION_VOICE_ENABLED=true`、补全新增键）
- Test: `tests/test_config_schema.py`、`tests/test_config_load.py`

**Interfaces:**
- Produces `Settings` 新字段：`rvc_url: str`、`rvc_dir: str`、`rvc_runtime_python: str`、`rvc_device: str`、`rvc_timeout: int`、`edge_tts_voice: str`、`edge_tts_rate: str`、`edge_tts_pitch: str`、`edge_tts_volume: str`、`pet_scale: float`；`tts_provider` 默认 `"rvc"`，允许集合 `{"pyttsx3", "gpt_sovits", "rvc"}`（否则 `ValueError`）。
- 键与默认值（spec §5.7.3 表 + `PET_SCALE`）：`TTS_PROVIDER` choices `("rvc","gpt_sovits","pyttsx3")` 默认 `"rvc"`；`RVC_URL=http://127.0.0.1:9890`；`RVC_DIR=RVC`；`RVC_RUNTIME_PYTHON=RVC/.venv/Scripts/python.exe`；`RVC_DEVICE=cuda:0`；`RVC_TIMEOUT=120`；`EDGE_TTS_VOICE=zh-CN-XiaoxiaoNeural`；`EDGE_TTS_RATE=+0%`；`EDGE_TTS_PITCH=+0Hz`；`EDGE_TTS_VOLUME=+0%`；`PET_SCALE=1.0`（group `ui`，标签「桌宠大小倍率」）。

- [ ] **Step 1: 写失败测试**
  - `tests/test_config_schema.py`：`NEW_KEYS` 增加上述 10 个 RVC/EDGE 键 + `PET_SCALE`；新增 `test_tts_provider_choices_and_default`：`choices == ("rvc","gpt_sovits","pyttsx3")`、`default == "rvc"`。
  - `tests/test_config_load.py::test_defaults` 追加断言：`s.rvc_url == "http://127.0.0.1:9890"`、`s.rvc_dir == "RVC"`、`s.rvc_device == "cuda:0"`、`s.rvc_timeout == 120`、`s.edge_tts_voice == "zh-CN-XiaoxiaoNeural"`、`s.pet_scale == 1.0`；新增 `test_rvc_provider_default_and_custom`：去掉 `TTS_PROVIDER` 时默认 `"rvc"`；`TTS_PROVIDER=bogus` 抛 `ValueError`；`TTS_PROVIDER=rvc` + 自定义 `RVC_URL`/`PET_SCALE=1.5` 正确读取（`pet_scale` 经 `clamp_scale` 钳制）。
- [ ] **Step 2: 跑测试确认失败** `... -m unittest tests.test_config_schema tests.test_config_load tests.test_env_example -v`。
- [ ] **Step 3: 实现** schema / Settings / load_settings（`rvc_url` 同 `gpt_sovits_url` 补 `http://` 并去尾斜杠；`pet_scale=clamp_scale(os.getenv("PET_SCALE", "1.0"))` 复用 `src.ui_protocol.clamp_scale`；`rvc_timeout=max(10, int(...))`）；`.env.example` 语音组补齐新键、注释更新为「rvc（edge-tts + RVC）/ gpt_sovits / pyttsx3」、`ui` 组加 `PET_SCALE=1.0`；本地 `.env` 同步（`TTS_PROVIDER=rvc`、`EMOTION_VOICE_ENABLED=true`）。
- [ ] **Step 4: 跑测试通过** `... -m unittest tests.test_config_schema tests.test_config_load tests.test_env_example -v`。
- [ ] **Step 5: Commit** `git add src/config_schema.py src/config.py .env.example tests/test_config_schema.py tests/test_config_load.py && git commit -m "feat(config): RVC/edge-tts/PET_SCALE settings; rvc default provider"`（**不要** `git add .env`）。

---

### Task 4: 情绪门控三处小改

**Files:**
- Modify: `src/emotion_detector.py:234-241`
- Modify: `src/voice_pipeline.py:42-50`
- Test: `tests/test_voice_pipeline.py`

**Interfaces:**
- Produces：`detect_emotion_for_voice` 最终兜底返回 `{"emotion": detect_emotion(text) 的结果, "ref_wav": "", "prompt_text": "", "prompt_lang": "ja"}`；`VoicePipeline._apply_emotion` 调用条件变为 `emo.get("ref_wav") or getattr(self._speaker, "emotion_without_ref", False)`。

- [ ] **Step 1: 写失败测试**（追加到 `tests/test_voice_pipeline.py`）

```python
class EmotionWithoutRefSpeaker(FakeSpeaker):
    emotion_without_ref = True


class EmotionGatingTests(unittest.TestCase):
    def test_emotion_without_ref_speaker_gets_update(self):
        speaker = EmotionWithoutRefSpeaker()
        vp = VoicePipeline(speaker, voice_mode="sakiko", emotion_enabled=True, player=lambda d, s, e: None)
        vp.run(iter(["太好了！太棒了！"]), threading.Event())
        self.assertEqual(len(speaker.emotions), 1)
        self.assertEqual(speaker.emotions[0]["emotion"], "excited")

    def test_detector_fallback_returns_real_emotion(self):
        from src.emotion_detector import detect_emotion_for_voice
        self.assertEqual(detect_emotion_for_voice("太好了！太棒了！", "sakiko")["emotion"], "excited")
        self.assertEqual(detect_emotion_for_voice("太好了！太棒了！", "sakiko")["ref_wav"], "")
```

- [ ] **Step 2: 跑测试确认失败** `... -m unittest tests.test_voice_pipeline -v`。
- [ ] **Step 3: 实现** 两处改动（`emotion` 变量在函数前面已算好，兜底直接用；`_apply_emotion` 一行条件）。
- [ ] **Step 4: 跑测试通过** `... -m unittest tests.test_voice_pipeline -v`。
- [ ] **Step 5: Commit** `git add src/emotion_detector.py src/voice_pipeline.py tests/test_voice_pipeline.py && git commit -m "fix(voice): emotion detection fallback + emotion_without_ref speakers"`

---

### Task 5: `src/rvc_tts.py`（RVCSpeaker + 纯函数）

**Files:**
- Create: `src/rvc_tts.py`
- Test: `tests/test_rvc_tts.py`（新建）

**Interfaces:**
- Produces:
  - `emotion_prosody(emotion: str, base: dict) -> dict` → `{"voice","rate","pitch","volume"}`；偏移 `excited (+8%, +4Hz)`、`cold (-6%, -3Hz)`、`doubt (-2%, +5Hz)`、其他 `(0, 0)`；在 `base` 的 `rate`/`pitch` 数值上加偏移，输出格式 `"+8%"` / `"-3Hz"`（`f"{v:+d}%"`）；无法解析的 base 值按 0 处理，非空 `voice` 原样保留。
  - `build_convert_payload(wav_bytes: bytes, rvc: dict) -> dict` → `audio_wav_b64`（base64）、`model_path`/`index_path`（项目相对路径解析为绝对路径，缺省 `""`）、`speaker_id`(0)、`pitch`（`f0_up_key`, 0）、`f0_method`（`"rmvpe"`）、`index_rate`(0.75)、`resample_sr`(0)、`rms_mix_rate`(0.25)、`protect`(0.33)、`filter_radius`(3)。
  - `to_wav_bytes(audio_bytes: bytes, ffmpeg_path: str = "") -> bytes`：先 `soundfile` 解码（`sf.read(BytesIO, dtype="float32")`）再 `sf.write(buf, data, sr, format="WAV")`；失败则用 `ffmpeg_path`（默认 `<项目根>/RVC/ffmpeg.exe`）转 wav；都失败抛 `RuntimeError`。
  - `_edge_synthesize(text: str, prosody: dict) -> bytes`（延迟 `import edge_tts`；`asyncio.run` 里 `Communicate(text, voice=..., rate=..., pitch=..., volume=...).stream()` 收集 `type == "audio"` 的 `data`；空结果抛 `RuntimeError`）。
  - `class RVCSpeaker`：类属性 `emotion_without_ref = True`；`__init__(self, *, rvc: dict, server_url: str, timeout: int = 120, edge_defaults: dict | None = None)`（`base_tts` 非空键覆盖 `edge_defaults`；`edge_defaults` 缺省 `voice="zh-CN-XiaoxiaoNeural"`, `rate="+0%"`, `pitch="+0Hz"`, `volume="+0%"`）；`update_emotion(emotion_config: dict) -> None`（只记 `emotion`，不动 ref_wav）；`synthesize(text: str) -> tuple[np.ndarray, int]`：`_edge_synthesize(text, emotion_prosody(self._emotion, self._base_tts))` → `to_wav_bytes` → `build_convert_payload` → `requests.post(f"{server_url}/convert", json=payload, timeout=timeout)`；`status_code >= 400` 抛 `RuntimeError("RVC 服务返回 {code}: {detail}")`；响应 wav 用 `sf.read(..., dtype="float32")` 返回 `(data, int(sr))`；任何其它异常包成 `RuntimeError(f"RVC 合成失败：{exc}")`（已是 `RuntimeError` 则原样抛）。

- [ ] **Step 1: 写失败测试** `tests/test_rvc_tts.py`（前导：`_wav_bytes(seconds=0.25, sr=24000)` 用 `sf.write` 生成 WAV 字节；`mock` 自 `unittest`）

```python
class EmotionProsodyTests(unittest.TestCase):
    base = {"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "pitch": "+0Hz", "volume": "+0%"}

    def test_normal_and_unknown_use_base(self):
        self.assertEqual(emotion_prosody("normal", self.base), self.base)
        self.assertEqual(emotion_prosody("weird", self.base), self.base)

    def test_offsets(self):
        self.assertEqual(emotion_prosody("excited", self.base)["rate"], "+8%")
        self.assertEqual(emotion_prosody("excited", self.base)["pitch"], "+4Hz")
        self.assertEqual(emotion_prosody("cold", self.base)["rate"], "-6%")
        self.assertEqual(emotion_prosody("cold", self.base)["pitch"], "-3Hz")
        self.assertEqual(emotion_prosody("doubt", self.base)["rate"], "-2%")
        self.assertEqual(emotion_prosody("doubt", self.base)["pitch"], "+5Hz")

    def test_offsets_add_to_configured_base(self):
        base = dict(self.base, rate="+5%", pitch="-2Hz")
        self.assertEqual(emotion_prosody("excited", base)["rate"], "+13%")
        self.assertEqual(emotion_prosody("excited", base)["pitch"], "+2Hz")


class ConvertPayloadTests(unittest.TestCase):
    def test_payload_fields_and_defaults(self):
        payload = build_convert_payload(b"wav", {
            "model_path": "characters/mutsumi/rvc/mutsumi.pth",
            "index_path": "characters/mutsumi/rvc/mutsumi.index",
            "f0_up_key": -2,
        })
        self.assertEqual(base64.b64decode(payload["audio_wav_b64"]), b"wav")
        self.assertTrue(os.path.isabs(payload["model_path"]))
        self.assertTrue(payload["model_path"].endswith("mutsumi.pth"))
        self.assertTrue(payload["index_path"].endswith("mutsumi.index"))
        self.assertEqual(payload["pitch"], -2)
        self.assertEqual(payload["f0_method"], "rmvpe")
        self.assertEqual(payload["speaker_id"], 0)
        self.assertEqual(payload["index_rate"], 0.75)
        self.assertEqual(payload["rms_mix_rate"], 0.25)
        self.assertEqual(payload["protect"], 0.33)
        self.assertEqual(payload["filter_radius"], 3)

    def test_missing_index_is_empty(self):
        self.assertEqual(build_convert_payload(b"wav", {"model_path": "m.pth"})["index_path"], "")


class ToWavBytesTests(unittest.TestCase):
    def test_wav_roundtrip(self):
        out = to_wav_bytes(_wav_bytes())
        data, sr = sf.read(io.BytesIO(out), dtype="float32")
        self.assertEqual(sr, 24000)
        self.assertGreater(len(data), 0)


class RVCSpeakerTests(unittest.TestCase):
    RVC = {"model_path": "characters/mutsumi/rvc/mutsumi.pth", "index_path": "",
           "f0_up_key": 0,
           "base_tts": {"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "pitch": "+0Hz", "volume": "+0%"}}

    def _speaker(self):
        return RVCSpeaker(rvc=dict(self.RVC), server_url="http://127.0.0.1:9890", timeout=30,
                          edge_defaults={"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "pitch": "+0Hz", "volume": "+0%"})

    def test_synthesize_edge_then_convert(self):
        wav = _wav_bytes()
        resp = mock.Mock(status_code=200, content=wav, text="")
        with mock.patch("src.rvc_tts._edge_synthesize", return_value=wav) as edge, \
             mock.patch("src.rvc_tts.requests.post", return_value=resp) as post:
            data, sr = self._speaker().synthesize("晚上好。")
        self.assertEqual(sr, 24000)
        self.assertEqual(edge.call_args[0][0], "晚上好。")
        self.assertEqual(edge.call_args[0][1]["rate"], "+0%")
        self.assertEqual(post.call_args[0][0], "http://127.0.0.1:9890/convert")
        self.assertIn("model_path", post.call_args[1]["json"])
        self.assertEqual(post.call_args[1]["timeout"], 30)

    def test_update_emotion_changes_prosody(self):
        wav = _wav_bytes()
        speaker = self._speaker()
        speaker.update_emotion({"emotion": "excited"})
        with mock.patch("src.rvc_tts._edge_synthesize", return_value=wav) as edge, \
             mock.patch("src.rvc_tts.requests.post", return_value=mock.Mock(status_code=200, content=wav, text="")):
            speaker.synthesize("太好了！")
        self.assertEqual(edge.call_args[0][1]["rate"], "+8%")
        self.assertEqual(edge.call_args[0][1]["pitch"], "+4Hz")

    def test_server_error_raises_runtime_error(self):
        resp = mock.Mock(status_code=500, content=b"", text='{"error":"boom"}')
        with mock.patch("src.rvc_tts._edge_synthesize", return_value=_wav_bytes()), \
             mock.patch("src.rvc_tts.requests.post", return_value=resp):
            with self.assertRaises(RuntimeError) as ctx:
                self._speaker().synthesize("你好")
        self.assertIn("RVC", str(ctx.exception))

    def test_edge_failure_raises_runtime_error(self):
        with mock.patch("src.rvc_tts._edge_synthesize", side_effect=OSError("offline")):
            with self.assertRaises(RuntimeError):
                self._speaker().synthesize("你好")

    def test_flag(self):
        self.assertTrue(RVCSpeaker.emotion_without_ref)
```

- [ ] **Step 2: 跑测试确认失败** `... -m unittest tests.test_rvc_tts -v`（`ModuleNotFoundError`）。
- [ ] **Step 3: 实现 `src/rvc_tts.py`**（按上面 Interfaces；`edge_tts` 延迟导入；`requests` 超时用 `self._timeout`）。
- [ ] **Step 4: 跑测试通过** `... -m unittest tests.test_rvc_tts -v`。
- [ ] **Step 5: Commit** `git add src/rvc_tts.py tests/test_rvc_tts.py && git commit -m "feat(tts): RVCSpeaker (edge-tts base -> RVC convert) with emotion prosody"`

---

### Task 6: `src/rvc_server.py`（本地常驻推理服务）

**Files:**
- Create: `src/rvc_server.py`
- Test: `tests/test_rvc_tts.py`（追加 server 相关测试类；可另建 `tests/test_rvc_server.py`）

**Interfaces:**
- 模块顶层**不得** `import src.*` 或 `import edge_tts`/RVC 模块（RVC venv 直接 `python src/rvc_server.py` 运行；RVC 的 import 只在 `RVCEngine.load()` 内做）；顶层只依赖 stdlib + numpy。
- Produces:
  - `encode_wav_int16(samples, sr: int) -> bytes`（float32 `[-1,1]` 或 int16 → 用 stdlib `wave` 写 16-bit PCM 单声道字节）。
  - `extract_vc_audio(result) -> tuple[np.ndarray, int]`：从 `vc_single` 返回值里找第一个 `(int-ish, ndarray)` 二元组（支持 `("Success.", (sr, audio))`、`(sr, audio)`、`("Success.", audio, sr)`）；找不到抛 `RuntimeError`。
  - `class RVCEngine`：`__init__(self, rvc_dir: str, device: str = "cuda:0", tmp_dir: str | None = None)`；`load(self) -> None`（`os.chdir(rvc_dir)`、`sys.path.insert(0, rvc_dir)`、构建 `configs.config.Config()` 与 `infer.modules.vc.modules.VC(config)`，按克隆后源码确认 `config.device` 设置方式）；`health(self) -> dict` → `{"ok": True, "device": ..., "models": [已缓存的模型路径...]}`；`convert(self, payload: dict) -> bytes`：校验 `audio_wav_b64`/`model_path`（缺失抛 `ValueError`），base64 解码写 `tmp_dir/<uuid>.wav`，按 `(model_path, speaker_id)` LRU(2) 调 `vc.get_vc(model_path)` 载入模型，调 `vc.vc_single(speaker_id, input_wav, pitch, None, f0_method, index_path, index_path, index_rate, filter_radius, resample_sr, rms_mix_rate, protect)`，`extract_vc_audio` → `encode_wav_int16`，`finally` 删临时文件。
  - `make_server(host: str, port: int, engine, lock: threading.Lock | None = None) -> ThreadingHTTPServer`：`GET /health` → 200 JSON；`POST /convert` → 读 `Content-Length` JSON，成功 200 `Content-Type: audio/wav` 无 `Content-Length` 也行（`send_header` 写上更稳）；`ValueError` → 400 `{"error": ...}`；其他异常 → 500 `{"error": ...}`；推理在 `lock` 内串行。
  - `main(argv=None)`：`--host 127.0.0.1 --port 9890 --rvc-dir RVC --device cuda:0 --tmp-dir runtime/rvc_tmp`；`serve_forever()`。

- [ ] **Step 1: 写失败测试**（`tests/test_rvc_server.py`）

```python
import base64
import io
import threading
import unittest

import numpy as np
import requests
import soundfile as sf

from src.rvc_server import encode_wav_int16, extract_vc_audio, make_server


def _wav(sr=24000):
    buf = io.BytesIO()
    sf.write(buf, np.zeros(sr // 4, dtype="float32"), sr, format="WAV")
    return buf.getvalue()


class PureHelperTests(unittest.TestCase):
    def test_encode_wav_int16(self):
        out = encode_wav_int16(np.array([0.0, 0.5, -0.5], dtype="float32"), 24000)
        data, sr = sf.read(io.BytesIO(out), dtype="float32")
        self.assertEqual(sr, 24000)
        self.assertEqual(len(data), 3)
        self.assertAlmostEqual(data[1], 0.5, places=2)

    def test_extract_vc_audio_shapes(self):
        arr = np.zeros(8, dtype="float32")
        self.assertEqual(extract_vc_audio(("Success.", (32000, arr)))[1], 32000)
        self.assertEqual(extract_vc_audio((32000, arr))[0].shape, (8,))
        self.assertEqual(extract_vc_audio(("Success.", arr, 32000))[1], 32000)
        with self.assertRaises(RuntimeError):
            extract_vc_audio(("Success.",))


class FakeEngine:
    def __init__(self):
        self.calls = []

    def health(self):
        return {"ok": True, "device": "cpu", "models": ["m.pth"]}

    def convert(self, payload):
        self.calls.append(payload)
        if payload.get("model_path") == "boom":
            raise RuntimeError("boom")
        return _wav()


class HttpServerTests(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.server = make_server("127.0.0.1", 0, self.engine)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_health(self):
        r = requests.get(f"{self.base}/health", timeout=5)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    def test_convert_ok(self):
        payload = {"audio_wav_b64": base64.b64encode(_wav()).decode(), "model_path": "m.pth"}
        r = requests.post(f"{self.base}/convert", json=payload, timeout=5)
        self.assertEqual(r.status_code, 200)
        self.assertIn("audio", r.headers.get("Content-Type", ""))
        self.assertEqual(len(self.engine.calls), 1)

    def test_convert_errors(self):
        r = requests.post(f"{self.base}/convert", json={}, timeout=5)
        self.assertEqual(r.status_code, 400)
        self.assertIn("error", r.json())
        payload = {"audio_wav_b64": base64.b64encode(_wav()).decode(), "model_path": "boom"}
        r = requests.post(f"{self.base}/convert", json=payload, timeout=5)
        self.assertEqual(r.status_code, 500)
        self.assertIn("boom", r.json()["error"])
```

Hmm — in `FakeEngine.convert`, missing `audio_wav_b64` must yield `ValueError` → the 400 test relies on validation in the *handler* or engine? Put validation in the handler factory `_validate_convert_payload(payload)` called before `engine.convert` (pure helper): requires `audio_wav_b64` non-empty str and `model_path` non-empty str else `ValueError`. Then `FakeEngine.convert` need not validate. Add to plan implementation notes.

- [ ] **Step 2: 跑测试确认失败**。
- [ ] **Step 3: 实现 `src/rvc_server.py`**（`RVCEngine.load()` 里对 RVC 源码的调用签名在克隆后对照 `infer/modules/vc/modules.py` 确认并留注释；`vc_single` 返回值交给 `extract_vc_audio` 兼容）。
- [ ] **Step 4: 跑测试通过** `... -m unittest tests.test_rvc_server -v`。
- [ ] **Step 5: Commit** `git add src/rvc_server.py tests/test_rvc_server.py && git commit -m "feat(rvc): local RVC inference server with health/convert endpoints"`

---

### Task 7: `TTSManager` rvc 分支 + `app.py` 接入 + 启动器

**Files:**
- Modify: `src/tts_manager.py`
- Modify: `src/app.py:64-92`（`--scale`）、`281-317`（pick_speaker / idle 文案）、`390` 附近
- Modify: `src/launcher.py:384-394`（overview 状态行）、`463-469`（试听按钮启用条件）、`615-691`（`_on_preview_voice` / `_tts_settings`）；新增模块级纯函数 `tts_provider_summary(env: dict) -> tuple[str, str]`
- Test: `tests/test_tts.py`（追加 rvc 分支测试）、`tests/test_launcher_logic.py`

**Interfaces:**
- Produces:
  - `TTSManager.__init__(self, settings, process_launcher=None, port_checker=None, health_checker=None)`
  - `TTSManager.speaker_for(voice, emotion_ref_dir=None)` 在 `tts_provider == "rvc"` 时返回 `RVCSpeaker | None`（voice 的 `rvc` 非 dict 或缺 `model_path` → `None`）；GPT-SoVITS 分支不变；
  - `ensure_running(timeout=90.0)`：`rvc` → `health_checker(rvc_url)`；未就绪且 `rvc_runtime_python`、`rvc_dir` 都非空才 `process_launcher(settings)`，每 0.5s 轮询健康直到 deadline；`gpt_sovits` 走原逻辑；
  - `_default_launch(settings)` 按 provider 分派：rvc 命令 `[abs(rvc_runtime_python), abs("src/rvc_server.py"), "--port", str(port), "--rvc-dir", abs(rvc_dir), "--device", settings.rvc_device]`，cwd=项目根，stdout/stderr 追加到 `runtime/rvc_server.log`；
  - `_default_health(url)`：GET `{url}/health` 2s 超时，200 且 JSON `ok` 为真 → True；
  - `launcher.tts_provider_summary(env)`：`rvc` → `("rvc", RVC_URL 或缺省 http://127.0.0.1:9890)`；`gpt_sovits` → `("gpt_sovits", GPT_SOVITS_URL 或缺省)`；其他 → `("pyttsx3", "")`。
  - `app.py`：`char_states` 初始化增加 `"text": "", "text_id": 0`；`speak_fn` 顺序（见任务 13）会在任务 13 改，本任务只改 `pick_speaker` 的 provider 判断为 `in ("gpt_sovits", "rvc")`、失败文案「[TTS] TTS 服务未就绪，本次只输出文字。」、idle 循环文案「闲置超时，已停止 TTS 服务。」、`_start_desktop_ui` 增加 `"--scale", str(settings.pet_scale)`。

- [ ] **Step 1: 写失败测试**
  - `tests/test_tts.py`：把 `_settings()` 的 base 增加 `rvc_url="http://127.0.0.1:9890"`, `rvc_dir="RVC"`, `rvc_runtime_python="RVC/.venv/Scripts/python.exe"`, `rvc_device="cuda:0"`, `rvc_timeout=120`, `edge_tts_voice="zh-CN-XiaoxiaoNeural"`, `edge_tts_rate="+0%"`, `edge_tts_pitch="+0Hz"`, `edge_tts_volume="+0%"`；新增：

```python
class TTSManagerRvcTests(unittest.TestCase):
    def test_ensure_running_rvc_uses_health_checker(self):
        calls = []

        def health(url):
            calls.append(url)
            return len(calls) >= 2  # first check fails, after launch succeeds

        launched = []
        m = TTSManager(_settings(tts_provider="rvc"), process_launcher=lambda s: launched.append(s) or FakeProc(),
                       health_checker=health)
        self.assertTrue(m.ensure_running(timeout=1.0))
        self.assertEqual(len(launched), 1)
        self.assertEqual(calls[0], "http://127.0.0.1:9890")

    def test_ensure_running_rvc_missing_runtime_returns_false(self):
        launched = []
        m = TTSManager(_settings(tts_provider="rvc", rvc_runtime_python=""),
                       process_launcher=lambda s: launched.append(s) or FakeProc(),
                       health_checker=lambda url: False)
        self.assertFalse(m.ensure_running(timeout=0.1))
        self.assertEqual(launched, [])

    def test_speaker_for_rvc(self):
        from src.rvc_tts import RVCSpeaker
        voice = {"id": "v", "rvc": {"model_path": "characters/mutsumi/rvc/mutsumi.pth", "base_tts": {"rate": "+2%"}}}
        m = TTSManager(_settings(tts_provider="rvc"))
        sp = m.speaker_for(voice)
        self.assertIsInstance(sp, RVCSpeaker)
        self.assertIsNone(m.speaker_for({"id": "v", "rvc": None}))
        self.assertIsNone(m.speaker_for({"id": "v"}))

    def test_default_launch_rvc_command(self):
        m = TTSManager(_settings(tts_provider="rvc"))
        with mock.patch("src.tts_manager.subprocess.Popen") as popen:
            m._default_launch(m._settings)
        cmd = popen.call_args[0][0]
        self.assertEqual(cmd[0], _abs_path("RVC/.venv/Scripts/python.exe"))
        self.assertTrue(cmd[1].endswith("rvc_server.py"))
        self.assertIn("--device", cmd)
        self.assertEqual(cmd[cmd.index("--device") + 1], "cuda:0")
        self.assertEqual(cmd[cmd.index("--port") + 1], "9890")

    def test_speaker_for_gpt_unchanged(self):
        voice = {"id": "v", "gpt_sovits": {"ref_wav": "a.wav"}}
        m = TTSManager(_settings(tts_provider="gpt_sovits"))
        self.assertIsNotNone(m.speaker_for(voice))
```
    （`_default_launch` 写日志文件时不要在单测里真开文件：用 `stdout=subprocess.DEVNULL` 或 `mock.patch`；若开日志文件请 `with` 安全处理——测试里已 mock Popen，只是打开文件句柄会泄漏；实现时先 `open(log, "ab")` 无可厚非，测试里用 `mock.patch("src.tts_manager.open", mock.mock_open(), create=True)` 或简单 `subprocess.DEVNULL`。**决定：rvc 的 `_default_launch` 用 `subprocess.DEVNULL`，日志由 `rvc_server.py` 自己不必写；若需要日志，`rvc_server.py` 不重定向，只保留 DEVNULL 以避免句柄问题。**）
  - `tests/test_launcher_logic.py` 追加 `tts_provider_summary` 三条断言。
- [ ] **Step 2: 跑测试确认失败**。
- [ ] **Step 3: 实现** `src/tts_manager.py`、`src/app.py`、`src/launcher.py`（`_on_preview_voice` 状态文案通用化：「试听：正在确认语音服务…」；失败提示按 provider 给不同 hint；`_tts_settings` 补齐 rvc/edge 字段且 `tts_provider=g("TTS_PROVIDER", "rvc").lower()`；试听按钮 `any(v.gpt_sovits or v.rvc ...)`；overview 用 `tts_provider_summary` 并检查对应 URL 端口）。
- [ ] **Step 4: 跑测试通过** `... -m unittest tests.test_tts tests.test_launcher_logic -v`。
- [ ] **Step 5: Commit** `git add src/tts_manager.py src/app.py src/launcher.py tests/test_tts.py tests/test_launcher_logic.py && git commit -m "feat(tts): TTSManager rvc lifecycle + launcher preview/settings; --scale arg"`

---

### Task 8: `requirements.txt` 加 edge-tts 并安装

**Files:** Modify `requirements.txt`（追加 `edge-tts>=7.4.2`）

- [ ] **Step 1:** 在 `requirements.txt` 末尾加 `edge-tts>=7.4.2`。
- [ ] **Step 2:** 安装：`.venv\Scripts\python.exe -m pip install "edge-tts>=7.4.2"`；验证 `.venv\Scripts\python.exe -c "import edge_tts, inspect; from edge_tts import Communicate; print(inspect.signature(Communicate.__init__))"` 打印出含 `voice` 的签名。
- [ ] **Step 3:** Commit `git add requirements.txt && git commit -m "chore(deps): add edge-tts base TTS"`

---

### Task 9: `scripts/setup_rvc.py`、忽略/分享规则、README；后台跑安装

**Files:**
- Create: `scripts/setup_rvc.py`
- Modify: `.gitignore`（加 `RVC/`、`characters/*/rvc/`）
- Modify: `scripts/prepare_share.py`（`EXCLUDE_NAMES` 加 `"RVC"`；`EXCLUDE_GLOBS` 加 `"characters/*/rvc/*"`；文件模式加 `"*.index"`）
- Modify: `README.md`、`README-分享.md`
- Test: `tests/test_prepare_share.py`、`tests/test_live2d_assets.py`（见任务 10）

**Interfaces:**
- `scripts/setup_rvc.py`：幂等；步骤函数 `clone_repo(rvc_dir)`（`git clone --depth 1 https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI.git RVC`）、`make_venv(rvc_dir)`（`uv venv --python 3.12 RVC/.venv`）、`install_torch(venv_py)`（`uv pip install --python <venv_py> torch==2.7.1+cu118 torchaudio==2.7.1+cu118 --index-url https://download.pytorch.org/whl/cu118`）、`install_requirements(venv_py)`（`uv pip install --python <venv_py> -r RVC/requirments_cu118_py312.txt`）、`ensure_ffmpeg(rvc_dir)`（下载 ffmpeg.exe/ffprobe.exe 静态构建到 `RVC/`，`ffmpeg.exe` 已存在且 >1MB 跳过；地址可用 `RVC_FFMPEG_URL`/`RVC_FFPROBE_URL` 覆盖）、`ensure_assets(rvc_dir)`（HF `lj1995/VoiceConversionWebUI` 的 `hubert_base/config.json`、`preprocessor_config.json`、`pytorch_model.bin` → `RVC/assets/hubert_base/`；`rmvpe.pt` → `RVC/assets/rmvpe/rmvpe.pt`；默认 `https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/...`，支持环境变量 `HF_ENDPOINT` 换镜像）、`self_check(rvc_dir)`（`RVC/.venv/Scripts/python.exe -c "import torch; print(torch.cuda.is_available())"` 与 `import configs.config, infer.modules.vc.modules`）。每个下载/安装步骤先检查产物存在（文件 > 阈值 / 已安装目录）再跳过；`--check` 只跑自检。顶层 `main()`。
- `tests/test_prepare_share.py` 追加：

```python
        # in test_build_share_filters_private_and_assets add:
        self._write("characters/mutsumi/rvc/mutsumi.pth")
        self._write("characters/sakiko/rvc/sakiko.index")
        self._write("RVC/requirements.txt", "x")
        # and to the `bad` tuple:
        "characters/mutsumi/rvc",
        "characters/sakiko/rvc",
        "RVC",
```

- [ ] **Step 1:** 改测试 → 失败。
- [ ] **Step 2:** 实现 `.gitignore` / `prepare_share.py` / `setup_rvc.py` 并让测试通过；写 README 段落（操作方式表加：拖动角色移动、悬停胶囊、滚轮缩放、右键菜单；语音段落改为「edge-tts 基础语音 + 本地 RVC 换音色，`scripts/setup_rvc.py` 一键安装，`RVC/` 与 `characters/*/rvc/` 仅本地」；配置示例更新 `TTS_PROVIDER=rvc` + 新键；`README-分享.md` 语音段同步）。
- [ ] **Step 3:** 后台运行安装：`cd /d D:\project_leaf && .venv\Scripts\python.exe scripts\setup_rvc.py > runtime\setup_rvc.log 2>&1`（`run_in_background`），同时继续任务 10–13。
- [ ] **Step 4:** Commit `git add scripts/setup_rvc.py scripts/prepare_share.py .gitignore tests/test_prepare_share.py README.md README-分享.md && git commit -m "feat(rvc): one-shot RVC setup script; exclude RVC assets from git/share; docs"`

---

### Task 10: vendor `ui/libs/qwebchannel.js`

**Files:**
- Create: `ui/libs/qwebchannel.js`（下载自 `https://cdn.jsdelivr.net/gh/qt/qtwebchannel@v6.8.0/examples/webchannel/shared/qwebchannel.js`，约 16KB，PySide6 6.11 不再随包附带）
- Modify: `src/desktop_ui.py:57-78`（`_ensure_ui_libs` targets 增加 `"qwebchannel.js": "https://cdn.jsdelivr.net/gh/qt/qtwebchannel@v6.8.0/examples/webchannel/shared/qwebchannel.js"`）
- Test: `tests/test_live2d_assets.py`（新增 `qwebchannel.js` 到 `test_libs_exist` 的列表）

- [ ] **Step 1:** 测试加 `qwebchannel.js`（`is_file` 且 >2048）→ 失败。
- [ ] **Step 2:** `curl -sL -o ui/libs/qwebchannel.js <URL>`；`_ensure_ui_libs` 加条目 → 测试通过。
- [ ] **Step 3:** Commit `git add ui/libs/qwebchannel.js src/desktop_ui.py tests/test_live2d_assets.py && git commit -m "feat(ui): vendor qwebchannel.js and auto-fetch entry"`

---

### Task 11: `ui/live2d.html` —— 气泡、胶囊、指针交互、缩放、命中矩形、桥接

**Files:**
- Modify: `ui/live2d.html`（重写布局/样式/脚本）
- Test: `tests/test_live2d_assets.py`（追加）

**Interfaces（精确契约，任务 12 依赖）:**
- 脚本顺序：`pixi.min.js` → `live2d.runtime.min.js` → `live2dcubismcore.min.js` → `live2d.min.js` → `qwebchannel.js` → 内联脚本。
- 新增全局 API：`setLive2DBubble(id, text)`、`clearLive2DBubble(id)`、`setLive2DChatting(flag)`；原有 API 全部保留。
- 桥对象：`leaf`，JS 可能调用的方法：`dragStart(id)` `dragBy(dx, dy)` `dragEnd()` `charClick(id)` `action(id, action)` `menu(id)` `zoom(id, direction)` `setHitRects(json)`。`qt` 未定义时（普通浏览器打开）所有桥调用静默跳过。
- 常量（与预览一致）：`DRAG_THRESHOLD = 5`、`HOVER_SHOW_MS = 140`、`HOVER_HIDE_MS = 350`、`TYPE_MS = 30`、`TYPE_SKIP_LEN = 160`、`LINGER_MIN = 8000`、`LINGER_MAX = 30000`、`ZOOM_UNUSED`（缩放步进在 Qt：±0.08）。
- 状态代码：状态/气泡分发需能处理「setter 先于 `initChars` 完成」：`PENDING[id]` 保存 `{status, emotion, text, bubbleShown}`，`setLive2DChatting` 值存全局；`initChars` 建完角色后统一回放。

- [ ] **Step 1: 写失败测试**（追加到 `tests/test_live2d_assets.py`）

```python
    def test_html_script_order_with_qwebchannel(self):
        self.assertLess(HTML.index('./libs/qwebchannel.js'), HTML.index('new QWebChannel'))
        self.assertLess(HTML.index('./libs/live2d.min.js'), HTML.index('./libs/qwebchannel.js'))

    def test_html_exposes_bubble_and_interaction_api(self):
        for api in ("setLive2DBubble", "clearLive2DBubble", "setLive2DChatting",
                    "dragStart", "dragBy", "dragEnd", "charClick", "setHitRects", "zoom(", "QWebChannel"):
            self.assertIn(api, HTML)
        for cls in (".bubble", ".bubble-text", ".pill", "bubble-name"):
            self.assertIn(cls, HTML)
        self.assertIn("wheel", HTML)

    def test_desktop_ui_has_no_qt_mouse_drag_overrides(self):
        src = (ROOT / "src" / "desktop_ui.py").read_text(encoding="utf-8")
        self.assertNotIn("_DragHandle", src)
        self.assertNotIn("_DragWebView", src)
        self.assertNotIn("def mouseMoveEvent", src)

    def test_desktop_ui_registers_bridge(self):
        src = (ROOT / "src" / "desktop_ui.py").read_text(encoding="utf-8")
        self.assertIn("QWebChannel", src)
        self.assertIn("registerObject(\"leaf\"", src)
        self.assertIn("_ClickThroughWatcher", src)
        self.assertIn("WS_EX_TRANSPARENT", src)
```
（后两个测试在任务 12 完成后通过；本任务先只加前两个，后两个留给任务 12。）

- [ ] **Step 2: 实现 `ui/live2d.html`**（结构/样式/脚本）：
  - 布局：`#stage { pointer-events: none }`，pixi canvas `pointer-events: none`；每个角色一个 `.slot`（absolute，`left = slotW*i`, `top 0`, `width slotW`, `height h`），内含 `.char`（命中盒，absolute，`pointer-events: auto; cursor: grab; touch-action: none`）、`.bubble`（`z-index:7`，默认 `opacity:0; visibility:hidden; pointer-events:none`，`.show` 时可见且 `pointer-events:auto`）、`.pill`（`z-index:8`，默认隐藏，`.show` 显示且 `pointer-events:auto`）、`.slot-name`（bottom-left）、`.slot-status`（top-right）。
  - `layout()`：`fit = Math.min((slotW * 0.94) / model.width, (h * 0.80) / model.height)`；`model.scale.set(fit)`；`model.x = left + slotW / 2`；`model.y = h - (model.height * fit) / 2`（底部锚定）。随后每个角色：`b = model.getBounds()`（无模型时 fallback：宽 `slotW*0.7` 居中、底对齐、高 `h*0.8`）；`.char` 矩形 = `[b.x-6, b.y-6, b.width+12, b.height+12]` 并夹在 slot 内；气泡 `left: 50%`、`bottom = Math.round(slotH - b.y - 12)`、`maxHeight = Math.round(Math.max(72, Math.min(160, b.y + 12)))`、`maxWidth = Math.min(240, slotW - 16)`；更新名字/状态位置；调用 `reportHits()`。
  - 气泡 CSS 照抄预览：卡片 `#FBF9F2`、`1px solid #DAD3C2`、`radius 10px`、`box-shadow 0 6px 18px rgba(50,44,30,.14)`、`padding 8px 12px 9px`、`width: max-content`；`::after` 底部 11px 旋转 45° 尾巴（同卡片色+边）；`.bubble-name` `500 11px` accent 色、`margin-bottom 3px`；`.bubble-text` 衬线体 `14px/1.55`、`white-space: pre-wrap`、`overflow-y: auto`、`user-select: text`、细滚动条。
  - 胶囊 CSS 照抄预览：`display:flex; flex-direction:column; gap:4px; padding:5px; background: rgba(251,249,242,.92); border:1px solid #DAD3C2; border-radius:22px; box-shadow…; opacity:0; transform: translateX(-6px); transition: opacity .16s ease-out, transform .16s ease-out`，`.show` 恢复；每个 `button.pill-btn` 32×32 圆、内联 SVG 16px 线性图标（打字=气泡、帮忙=星、聊聊=双气泡、停止=方框、更多=⋯），`title` 即 tooltip（原预览的自定义 tooltip 可省略：`title` 属性更简单，采用 `title`）。
  - 胶囊按钮来自 `pill_buttons` 语义：4 个按钮 `data-act = text_input | agent | group_chat(或 stop_chat) | menu`；`char_count < 2 && !chatting` 时第三个 `disabled = true`；`setLive2DChatting(flag)` 时把第三个按钮的 `data-act`、图标、`title`（「她们聊聊」↔「停止闲聊」）、disabled 状态更新。
  - 放置：`placePill(slot, id)`：右侧 `x = (charRect.right - slotRect.left) + 6 + 4`，若 `x + pillW > slotW - 2` 则放左侧 `x = (charRect.left - slotRect.left) - 6 - 4 - pillW`；`top = (charRect.top - slotRect.top) + charRect.height * 0.42`；夹在 slot 内。
  - 气泡状态机（照预览 `RT` 结构，加入 stale 守卫）：
    - `startSpeak(id, text)`：清 `typeTimer`/`lingerTimer`；`s.text = text; s.textId += 1` 不在此处（由 Python 控制）→ 直接 `rt = {text, typing: true, hovered: false, ...}`；`RT[id] = rt`；重置 `.bubble-text` 为空并 `bubble.classList.add("show")`；≤160 字用 `setInterval(TYPE_MS)` 逐字追加，回调首行 `if (RT[id] !== rt) { clearInterval(rt.typeTimer); return; }`；完成或 >160 字走 `finishTyping(id)`；`reportHits()`。
    - `finishTyping(id)`：`rt.typing = false; bubbleText.textContent = rt.text`；若 `c.status === "speaking"` → `setStatus(id, "idle")`（气泡常驻由状态驱动：状态离开 speaking 才开始停留计时）；`lingerLeft = Math.max(LINGER_MIN, Math.min(LINGER_MAX, rt.text.length * 150))`；100ms `setInterval`：首行 stale 守卫；`if (rt.hovered || dragActive) return;`；`--lingerLeft <= 0` → `hideBubble(id)`。**注意**：由 `setLive2DStatus(id, "speaking") → 非 speaking` 的转移触发 `startLinger(id)`（若正在 typing 则 `finishTyping` 直接收尾全显）；`setLive2DStatus` 设为 `speaking` 时清 `lingerTimer` 并取消 linger。
    - `clearLive2DBubble(id)`：清两计时器、`bubble.classList.remove("show")`、`reportHits()`。
    - `bubble` 的 `mouseenter/mouseleave` 设 `RT[id].hovered`；悬停期间 linger 暂停（计时循环里 `if (rt.hovered) return;`）。
  - 指针（绑定在 `.char` 上，事件里 `cid` 闭包）：`pointerdown`（仅左键）记录起点、`setPointerCapture(ev.pointerId)`、`ev.preventDefault()`、隐藏胶囊；`pointermove`：未进入拖动且 `Math.hypot(dx, dy) > 5` → `dragActive = true`、隐藏胶囊、`bridge.dragStart(cid)`；拖动中每帧 `bridge.dragBy(ev.movementX || (ev.screenX - lastSX), ev.movementY || (ev.screenY - lastSY))`（**不乘** `devicePixelRatio`，CSS px 与 Qt 逻辑 px 1:1）；`pointerup`：拖动中 → `bridge.dragEnd()`、`dragActive=false`；否则 → `bridge.charClick(cid)`；`pointercancel` → 拖动中则 `dragEnd()`。
  - 悬停：`.char` `pointerenter` → 清隐藏计时、`setTimeout(showPill, 140)`；`pointerleave` → 清显示计时、`setTimeout(hidePillIfIdle, 350)`（若 `!hoverChar && !hoverPill` 则隐藏）；`.pill` `pointerenter/leave` 维护 `hoverPill`；拖动中不显示；隐藏胶囊时 `reportHits()`。
  - `.char` `contextmenu` → `ev.preventDefault(); bridge.menu(cid)`；`window.addEventListener("contextmenu", e => e.preventDefault())` 兜底。
  - `.char` `wheel`（`{passive: false}`）→ `ev.preventDefault(); bridge.zoom(cid, ev.deltaY < 0 ? 1 : -1)`。
  - `.pill` 按钮 `click` → `act = btn.dataset.act`；`act === "menu"` → `bridge.menu(cid)`；否则 `bridge.action(cid, act)`；点击后隐藏胶囊。
  - `reportHits()`：40ms debounce，汇总每个角色：`.char` 矩形（若存在）、`.bubble.show` 的 `getBoundingClientRect()`（相对窗口 `#stage` 左上角，即 `x + scrollX`，窗口无滚动）、`.pill.show` 的矩形；输出 `[[x,y,w,h], ...]`（四舍五入 1 位小数），`bridge.setHitRects(JSON.stringify(rects))`。
  - `setLive2DStatus(id, status)`：若目标不存在记 `PENDING[id].status`；存在则原有逻辑 + `renderStatus` + 状态变化时：变为 `speaking` → 取消 linger；离开 `speaking` → 若气泡显示中则 `startLinger(id)`；并 `reportHits()`。
  - `initChars` 完成后：`applyPending()` 回放 `PENDING`（status/emotion/text/chatting）；`reportHits()`。
  - `window.addEventListener("resize", () => setTimeout(layout, 60))` 保留。
  - `connectBridge()`：`if (window.QWebChannel && window.qt && qt.webChannelTransport) new QWebChannel(qt.webChannelTransport, ch => { bridge = ch.objects.leaf; });` 在脚本末尾调用（`qt` 由 QtWebEngine 注入，时机在页面脚本运行时可能已存在；若不存在则 `window.addEventListener("load", connectBridge)` 再试一次）。

- [ ] **Step 3: 跑资产测试通过** `... -m unittest tests.test_live2d_assets -v`。
- [ ] **Step 4: Commit** `git add ui/live2d.html tests/test_live2d_assets.py && git commit -m "feat(live2d): speech bubble, hover pill, pointer drag, wheel zoom, hit-rect reporting"`

---

### Task 12: `src/desktop_ui.py` —— 桥、桥接动作、穿透、位置/缩放记忆、重载回放

**Files:**
- Modify: `src/desktop_ui.py`
- Test: `tests/test_desktop_text_bubble.py`（新建）、`tests/test_desktop_ui_bridge_logic.py`（新建）、`tests/test_live2d_assets.py`（任务 11 留下的两条）

**Interfaces:**
- `_LeafBridge(QObject)`（`@Slot` 方法，无 parent 构造）：`dragStart(str)`、`dragBy(float, float)`、`dragEnd()`、`charClick(str)`、`action(str, str)`、`menu(str)`、`zoom(str, int)`、`setHitRects(str)` → 分别转调窗口的 `drag_start(cid)`、`drag_by(dx, dy)`、`drag_end()`、`on_char_click(cid)`、`on_bridge_action(cid, action)`、`on_menu_requested(cid)`、`on_zoom_requested(direction)`、`on_hit_rects(json)`。
- `_CharWindow` 新增构造参数：`on_char_click=None`、`on_action=None`（复用 `on_menu_action` 即可 → 桥的 `action` 调 `self._on_menu_action(action, cid)`）、`on_menu_action`、`on_zoom=None`、`on_drag_end=None`、`on_page_loaded=None`。
  - 方法：`drag_start(cid)`（置 `_dragging=True`、清 `_drag_accum=(0.0,0.0)`）；`drag_by(dx, dy)`（`ix, iy, acc = step_drag(self._drag_accum, dx, dy)`；`self._drag_accum = acc`；`if ix or iy: self.move(self.x() + ix, self.y() + iy)`）；`drag_end()`（`_dragging=False`、`_drag_accum=(0.0,0.0)`、调 `self._on_drag_end()`）；`on_char_click(cid)` → `self._on_char_click(cid)`；`on_menu_requested(cid)` → `self._show_context_menu(cid, QCursor.pos())`；`on_zoom_requested(direction)` → `self._on_zoom(direction)`；`on_hit_rects(json)`（`parse_hit_rects` → `self._hit_rects`、`self._hit_rects_ready = bool(rects)`）；`_show_context_menu(self, target: str, global_pos)`（旧 `_char_at` 推断 target 的逻辑删除，由 JS 传 cid；`menu.exec(global_pos)`）；`_on_load_finished(ok)`（`_page_loaded=True`、清空 `_hit_rects`/`_hit_rects_ready`、调 `self._on_page_loaded(self)`）；`set_click_through(self, flag: bool)`（Windows ctypes `GetWindowLongPtrW/SetWindowLongPtrW`，`GWL_EXSTYLE=-20`，置/清 `WS_EX_TRANSPARENT(0x20)` 且始终保留 `WS_EX_LAYERED(0x80000)`；非 Windows 直接 return）。
  - 删除 `_DragWebView`、`_DragHandle`、`self._drag_handle`、`setContextMenuPolicy`/`customContextMenuRequested`；`self._web = QWebEngineView(self)`；`QWebChannel`：`channel = QWebChannel(self._web.page()); channel.registerObject("leaf", _LeafBridge(self)); self._web.page().setWebChannel(channel)`。
- `_ClickThroughWatcher(QObject)`：`__init__(self, window, input_open_fn, enabled: bool)`；`QTimer(self)` 50ms → `should_be_click_through(...)`（cursor `(QCursor.pos().x(), QCursor.pos().y())`、win_origin `(win.x(), win.y())`、`rects=win._hit_rects`、`has_rects=win._hit_rects_ready`、`dragging=win._dragging`、`input_open=input_open_fn()`、`enabled`）；只在 `flag != win._click_through` 时调 `win.set_click_through(flag)` 并记状态；`enabled = sys.platform == "win32" and os.getenv("PET_CLICK_THROUGH", "true").strip().lower() not in ("0","false","no")`。
- `DesktopController` 新构造参数（都有默认值，旧调用兼容）：`scale: float = 1.0`、`window_state_path: Path | None = None`、`screens_provider=None`（默认 `lambda: [ (g.x(), g.y(), g.width(), g.height()) for g in QApplication.screens() 的 availableGeometry ]`）。
  - 状态：`_scale`、`_window_state_path`（默认 `state_path.parent / "pet_window.json"`）、`_drag`?、`_save_timer = QTimer(self)`（singleShot，400ms，超时写 `format_window_state(main.x(), main.y(), self._scale)`）、读存档（异常忽略）→ `resolve_window_origin((x, y), saved_pos, scaled_main_size, screens)` 得初始 `_origin`；初始 `_scale = clamp_scale(saved_scale) if saved_scale is not None else clamp_scale(scale)`。
  - `_sync_windows`：主窗基准 `window_size_for(len(ids), base=self._base_size)`、拆出窗 `self._base_size`，统一 `scaled_window_size(base, self._scale)`；已存在且尺寸变化：`anchored_origin((win.x(), win.y()), (win.width(), win.height()), (wx, wy))` 后 `win.setGeometry(ax, ay, wx, wy)`（不再裸 `resize`）。新窗口传 `on_char_click=self._on_char_click`、`on_zoom=self._handle_zoom`、`on_drag_end=self._schedule_save`、`on_page_loaded=self._replay_window`；创建后挂 `self._click_watchers[key] = _ClickThroughWatcher(win, lambda: self._input_bar.isVisible(), self._click_through_enabled)`；窗口关闭时删 watcher。
  - `_on_char_click(cid)`：设置 `_input_bar` 占位符 `对 {name} 说…` 与 stop mode；锚点 `cx = win.x() + int(win.width() * (idx + 0.5) / len(win.char_ids))`, `cy = win.y() + win.height() - 54`, `show_for(cx, cy)`；`_handle_action("text_input", target)` 改为直接调 `_on_char_click(target)`。
  - `_handle_action` 增加 `"zoom_in"` / `"zoom_out"` → `self._handle_zoom(+1 / -1)`。
  - `_handle_zoom(direction)`：`new = clamp_scale(self._scale + 0.08 * direction)`；不变则 return；对每个窗口按各自基准算新尺寸 + `anchored_origin` → `setGeometry`；`self._scale = new`；`_schedule_save()`。
  - `_schedule_save()`：`self._save_timer.start(400)`；超时回调写文件（`main = self._windows.get("main")` 存在才写）。
  - `_apply_state_payload` 改造：先读 `chatting`，变化时对所有窗口 `run_js(f"window.setLive2DChatting({'true' if chatting else 'false'});")` 再更新 `_chatting`；每个 cid 处理 `text`/`text_id`：`text_id = int(info.get("text_id", 0) or 0)`，`if text and text_id and text_id != prev.get("text_id", 0): run_js(setLive2DBubble(cid, text))`；`_last_state[cid]` 保存 `status/emotion/voice/text/text_id`。
  - `_apply_window_commands`：`ctype == "interrupt"` → 对所有窗口/角色 `run_js(clearLive2DBubble(cid))`（新增分支，不影响已有分支）。
  - `_replay_window(win)`：对该窗口的 cid 依次 `setLive2DStatus`（总是）、`setLive2DEmotion`（emotion 非空时）、`setLive2DBubble`（`text` 非空时，忽略 text_id 缓存）、最后 `setLive2DChatting(self._chatting)`。
  - `_InputBar.set_placeholder(text)`；`show_for` 不变。
  - `_ACTION_LABELS` 加 `"zoom_in": "放大"`, `"zoom_out": "缩小"`。
  - `main()` argparse 增加 `--scale`（float default 1.0），传 `DesktopController(..., scale=args.scale)`。
- 任务 11 留下的 `test_desktop_ui_has_no_qt_mouse_drag_overrides`、`test_desktop_ui_registers_bridge` 在实现后转绿。

- [ ] **Step 1: 写失败测试**
  - `tests/test_desktop_ui_bridge_logic.py`：

```python
import types
import unittest

from src.desktop_ui import _LeafBridge, _CharWindow


class BridgeDelegationTests(unittest.TestCase):
    def test_bridge_forwards_to_window(self):
        calls = []
        class W:
            def drag_start(self, cid): calls.append(("drag_start", cid))
            def drag_by(self, dx, dy): calls.append(("drag_by", dx, dy))
            def drag_end(self): calls.append(("drag_end",))
            def on_char_click(self, cid): calls.append(("on_char_click", cid))
            def on_bridge_action(self, cid, act): calls.append(("on_bridge_action", cid, act))
            def on_menu_requested(self, cid): calls.append(("on_menu_requested", cid))
            def on_zoom_requested(self, d): calls.append(("on_zoom_requested", d))
            def on_hit_rects(self, raw): calls.append(("on_hit_rects", raw))
        b = _LeafBridge(W())
        b.dragStart("a"); b.dragBy(1.5, -2.0); b.dragEnd(); b.charClick("a")
        b.action("a", "text_input"); b.menu("a"); b.zoom("a", 1); b.setHitRects("[]")
        self.assertEqual(calls, [
            ("drag_start", "a"), ("drag_by", 1.5, -2.0), ("drag_end",), ("on_char_click", "a"),
            ("on_bridge_action", "a", "text_input"), ("on_menu_requested", "a"),
            ("on_zoom_requested", 1), ("on_hit_rects", "[]"),
        ])


class HitRectHandlerTests(unittest.TestCase):
    def test_on_hit_rects_sets_ready_only_when_non_empty(self):
        fake = types.SimpleNamespace(_hit_rects=[], _hit_rects_ready=False)
        _CharWindow.on_hit_rects(fake, "[[1,2,3,4]]")
        self.assertEqual(fake._hit_rects, [(1.0, 2.0, 3.0, 4.0)])
        self.assertTrue(fake._hit_rects_ready)
        _CharWindow.on_hit_rects(fake, "[]")
        self.assertEqual(fake._hit_rects, [])
        self.assertFalse(fake._hit_rects_ready)
        _CharWindow.on_hit_rects(fake, "garbage")
        self.assertFalse(fake._hit_rects_ready)
```

  - `tests/test_desktop_text_bubble.py`：

```python
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from src.desktop_ui import DesktopController


class FakeWindow:
    def __init__(self, char_ids, x=0, y=0, w=360, h=500):
        self.char_ids = list(char_ids)
        self.scripts = []
        self._x, self._y, self._w, self._h = x, y, w, h
    def run_js(self, script): self.scripts.append(script)
    def x(self): return self._x
    def y(self): return self._y
    def width(self): return self._w
    def height(self): return self._h


class FakeInputBar:
    def __init__(self):
        self.placeholder = None
        self.shown_at = None
        self.stop_mode = None
    def set_stop_mode(self, mode): self.stop_mode = mode
    def set_placeholder(self, text): self.placeholder = text
    def show_for(self, cx, cy): self.shown_at = (cx, cy)


class ControllerBubbleTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.win = FakeWindow(["mutsumi", "sakiko"], x=100, y=50, w=680, h=500)
        c = DesktopController.__new__(DesktopController)
        c._last_timestamp = -1
        c._chatting = False
        c._last_state = {}
        c._order = ["mutsumi", "sakiko"]
        c._windows = {"main": self.win}
        c._char_defs = {
            "mutsumi": {"id": "mutsumi", "name": "若叶睦"},
            "sakiko": {"id": "sakiko", "name": "丰川祥子"},
        }
        c._detached = set()
        c._command_path = self.dir / "commands.jsonl"
        c._input_bar = FakeInputBar()
        c._max_detached = 0
        self.c = c

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _payload(self, ts, mutsumi, **extra):
        payload = {"timestamp": ts, "chatting": extra.get("chatting", False),
                   "characters": {"mutsumi": mutsumi, "sakiko": {"status": "idle", "emotion": "", "voice": "sakiko"}}}
        return payload

    def test_bubble_dispatched_on_new_text_id(self):
        self.c._apply_state_payload(self._payload(1, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "晚上好。", "text_id": 1}))
        joined = "\n".join(self.win.scripts)
        self.assertIn('setLive2DBubble("mutsumi", "晚上好。")', joined)
        self.assertIn('setLive2DStatus("mutsumi", "speaking")', joined)

    def test_same_text_id_not_redispatched(self):
        self.c._apply_state_payload(self._payload(1, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "晚上好。", "text_id": 1}))
        self.win.scripts.clear()
        self.c._apply_state_payload(self._payload(2, {"status": "idle", "emotion": "", "voice": "mutsumi", "text": "晚上好。", "text_id": 1}))
        self.assertNotIn("setLive2DBubble", "\n".join(self.win.scripts))
        self.assertIn('setLive2DStatus("mutsumi", "idle")', "\n".join(self.win.scripts))

    def test_new_text_id_replaces_bubble(self):
        self.c._apply_state_payload(self._payload(1, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "一", "text_id": 1}))
        self.win.scripts.clear()
        self.c._apply_state_payload(self._payload(2, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "二", "text_id": 2}))
        self.assertIn('setLive2DBubble("mutsumi", "二")', "\n".join(self.win.scripts))

    def test_chatting_flag_synced_only_on_change(self):
        self.c._apply_state_payload(self._payload(1, {"status": "idle", "emotion": "", "voice": "mutsumi"}, chatting=True))
        self.assertIn("setLive2DChatting(true)", "\n".join(self.win.scripts))
        self.win.scripts.clear()
        self.c._apply_state_payload(self._payload(2, {"status": "idle", "emotion": "", "voice": "mutsumi"}, chatting=True))
        self.assertNotIn("setLive2DChatting", "\n".join(self.win.scripts))

    def test_stale_timestamp_ignored(self):
        self.c._apply_state_payload(self._payload(5, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "hi", "text_id": 1}))
        self.win.scripts.clear()
        self.c._apply_state_payload(self._payload(3, {"status": "idle", "emotion": "", "voice": "mutsumi", "text": "x", "text_id": 2}))
        self.assertEqual(self.win.scripts, [])

    def test_interrupt_clears_bubbles_for_all_chars(self):
        self.c._command_path.write_text('{"type":"interrupt"}\n', encoding="utf-8")
        self.c._apply_window_commands()
        joined = "\n".join(self.win.scripts)
        self.assertIn('clearLive2DBubble("mutsumi")', joined)
        self.assertIn('clearLive2DBubble("sakiko")', joined)

    def test_char_click_anchors_input_to_slot(self):
        self.c._on_char_click("sakiko")
        self.assertEqual(self.c._input_bar.placeholder, "对 丰川祥子 说…")
        # slot 2 of 2 in a 680px window at x=100 → center 100 + 680*1.5/2 = 610; y = 50 + 500 - 54 = 496
        self.assertEqual(self.c._input_bar.shown_at, (610, 496))

    def test_replay_window_resends_full_state(self):
        self.c._last_state = {"mutsumi": {"status": "speaking", "emotion": "excited", "voice": "mutsumi", "text": "晚上好。", "text_id": 3},
                              "sakiko": {"status": "idle", "emotion": "", "voice": "sakiko", "text": "", "text_id": 0}}
        self.c._chatting = True
        self.c._replay_window(self.win)
        joined = "\n".join(self.win.scripts)
        self.assertIn('setLive2DStatus("mutsumi", "speaking")', joined)
        self.assertIn('setLive2DEmotion("mutsumi", "excited", "mutsumi")', joined)
        self.assertIn('setLive2DBubble("mutsumi", "晚上好。")', joined)
        self.assertIn("setLive2DChatting(true)", joined)
        self.assertNotIn('setLive2DBubble("sakiko"', joined)
```

  - `test_live2d_assets.py` 里任务 11 留的两条测试在本任务转绿。

- [ ] **Step 2: 跑测试确认失败** `... -m unittest tests.test_desktop_text_bubble tests.test_desktop_ui_bridge_logic -v`。
- [ ] **Step 3: 实现 `src/desktop_ui.py`**（按上面 Interfaces；`_apply_state_payload` 的 JS 字符串用 `json.dumps(..., ensure_ascii=False)` 生成，与测试断言里的引号一致）。
- [ ] **Step 4: 跑测试通过** `... -m unittest tests.test_desktop_text_bubble tests.test_desktop_ui_bridge_logic tests.test_live2d_assets tests.test_desktop_ui_logic tests.test_desktop_ui_actions -v`。
- [ ] **Step 5: Commit** `git add src/desktop_ui.py tests/test_desktop_text_bubble.py tests/test_desktop_ui_bridge_logic.py && git commit -m "feat(desktop-ui): QWebChannel bridge, bubble dispatch, click-through watcher, position/scale memory, page reload replay"`

---

### Task 13: `src/app.py` —— `text`/`text_id` 与 `speak_fn` 顺序

**Files:** Modify `src/app.py:245-247, 361-392`

**Interfaces:**
- `char_states` 初始值：`{"status": "idle", "emotion": "", "voice": "mutsumi", "text": "", "text_id": 0}`。
- `speak_fn(cid, text, stop_event)` 新顺序（必须**先**气泡后 `pick_speaker`）：

```python
    def speak_fn(cid: str, text: str, stop_event) -> None:
        # 先写台词并推送状态：pick_speaker 里的 RVC 冷启动可能阻塞数十秒，气泡不能等。
        char_states[cid] = dict(char_states[cid])
        char_states[cid]["text"] = text
        char_states[cid]["text_id"] = int(char_states[cid].get("text_id", 0)) + 1
        for other in char_order:
            if other != cid and char_states[other]["status"] in ("speaking", "thinking"):
                char_states[other]["status"] = "idle"
        char_states[cid]["status"] = "speaking"
        push_state()
        speaker, voice_mode = pick_speaker(cid)
        emotion = ""
        try:
            emotion = detect_emotion_for_voice(text, voice_mode).get("emotion", "")
        except Exception:  # noqa: BLE001
            emotion = ""
        char_states[cid]["emotion"] = emotion
        char_states[cid]["voice"] = voice_mode
        push_state()
        ...（note_activity / 播报 / 结束置 idle + push_state 保持原样）
```

- [ ] **Step 1:** 改 `app.py`（此任务无单测；`tests.test_app_helpers` 与全套单测须绿）。
- [ ] **Step 2:** 跑 `... -m unittest discover -s tests` 全绿。
- [ ] **Step 3: Commit** `git add src/app.py && git commit -m "feat(app): publish speech text/text_id before speaker pick so bubbles never wait on TTS cold start"`

---

### Task 14: 真机冒烟 + 全套测试

**Files:** 无（仅验证）

- [ ] **Step 1:** 全套单测：`.venv\Scripts\python.exe -m unittest discover -s tests` → 全绿（234+ 新增）。
- [ ] **Step 2:** 真机验证（按 `spec` 5.9）：
  1. 用临时 `runtime` 目录起 `python -m src.desktop_ui --characters '<两角色 JSON>' --state <tmp>/state.json --commands <tmp>/commands.jsonl --scale 1.0`；用 PowerShell 写 state JSON 驱动气泡（`status=speaking, text=…`、`text_id` 递增）→ 截图确认气泡位置/尾巴/打字机；`status=idle` 后停留数秒淡出。
  2. 悬停角色 → 胶囊 140ms 出现；点「打字」→ 输入条锚定到该角色槽位下方、占位符 `对 若叶睦 说…`。
  3. 拖动角色移动窗口；松开后 `runtime/pet_window.json` 出现 `{"main":[x,y],"scale":1.0}`；重启窗口后位置恢复。
  4. 滚轮/菜单「放大」「缩小」→ 以脚底为锚点缩放，`scale` 写入存档；重启后保持。
  5. 空白处点击落到桌面（穿透）；点击角色/气泡/胶囊正常；拖动期间不穿透；`PET_CLICK_THROUGH=false` 时整窗接收鼠标。
  6. 右键角色 → Qt 菜单在光标处弹出；Escape 关闭；右键不再出现 Chromium 默认菜单。
  7. 写 `{"type":"interrupt"}` → 气泡立即消失。
  8. 改动 `L2D_WINDOW_X/Y` 显式坐标 → 优先于存档。
- [ ] **Step 3:** 修复冒烟中发现的问题并提交（`fix(desktop-ui): …`）。

---

### Task 15: RVC 环境安装完成后 —— 模型导入与实测（等压缩包就绪）

**Files:**
- `characters/mutsumi/rvc/*.pth|*.index`、`characters/sakiko/rvc/*.pth|*.index`（本地、gitignored）
- Possibly modify `characters/*/character.json` 的 `rvc` 参数（`f0_up_key`、`base_tts`）

- [ ] **Step 1:** 确认 `D:\度盘下载\两团RVC语言模型.zip` 下载完成；解压到临时目录（ASCII 路径），列出 `.pth`/`.index` 与 `*.index` 对应关系；按角色映射（睦 / Mortis / 祥子）复制为 `mutsumi.pth/mutsumi.index`、`mortis.pth/mortis.index`、`sakiko.pth/sakiko.index`（**只复制、不改源压缩包**）。
- [ ] **Step 2:** 等 `scripts/setup_rvc.py` 自检通过（`runtime/setup_rvc.log` 末尾 `[OK]`；`RVC/.venv/Scripts/python.exe -c "import torch; print(torch.cuda.is_available())"` → `True`）。
- [ ] **Step 3:** 启动服务冒烟：`.venv\Scripts\python.exe -c` 用 `TTSManager`（`TTS_PROVIDER=rvc`）拉起服务 → `GET /health` 200；用 `.venv\Scripts\python.exe` 跑 `RVCSpeaker.synthesize("晚上好，我是若叶睦。")` 保存 `runtime/rvc_smoke_<id>.wav` 听感检查；按听感调 `f0_up_key`（±12 半音内）与 `base_tts`（睦：晓晓系；Mortis/祥子按听感），把最终值写回 `character.json`。
- [ ] **Step 4:** 启动器「试听」按钮对三角色可用；主程序 `speak_fn` 出语音且气泡同步；`stop_if_idle` 闲置停止生效（把 `TTS_IDLE_STOP_SECONDS` 临时调小验证）。
- [ ] **Step 5: Commit**（仅 `character.json` 参数变化；模型文件被 gitignore）：`git add characters/mutsumi/character.json characters/sakiko/character.json && git commit -m "chore(characters): tune RVC voice params"`

---

## 执行顺序建议

1. 先后台起任务 9 的 `setup_rvc.py`（耗时最长、与其它任务无依赖）——注意需要任务 9 的脚本先写好。
2. 任务 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9（写脚本并后台跑）→ 10 → 11 → 12 → 13 → 14（冒烟）→ 15（等压缩包/安装完成）。
3. UI 轨（10–13）与 RVC 轨（5–8）可在两个并行子代理间分派，但 `app.py` 由同一人最后改，避免冲突。
