# 角色包（characters/）

每个角色一个文件夹：`characters/<id>/character.json`。桌面端用 `.env` 的 `ACTIVE_CHARACTERS=mutsumi,sakiko` 选择同屏角色（第一个为主角色），Bot 用 `characters/manifest.json` 的 `active`。

## 目录结构（统一约定）

所有与角色相关的文件都收在 `characters/<id>/` 下：

```
characters/
├─ manifest.json                # Bot 当前激活人设
├─ README.md
├─ mutsumi/                     # 若叶睦（桌面 + Bot；睦 / Mortis 双语音）
│  ├─ character.json            # 角色包配置（唯一入口）
│  ├─ role_card.json            # 桌面角色卡（与用户的关系）
│  ├─ role_card_bot.json        # Bot 群聊角色卡
│  ├─ live2d/                   # Live2D 模型（随私人仓库提交，不进分享包）
│  │  └─ 338_casual-2023/
│  ├─ tts/                      # GPT-SoVITS 权重与参考音频（权重大文件以 *.partNNN 分片进私人仓库）
│  │  ├─ mutsumi/               # *.ckpt = GPT，*.pth = SoVITS，+ 参考 wav
│  │  └─ mortis/                # Mortis 的权重与参考音频
│  ├─ rvc/                      # RVC 模型（.pth 直接提交；.index 大文件分片提交）
│  └─ emotions/                 # 情绪参考音频 + reference_texts.json
│     ├─ mutsumi/{normal,excited,cold,doubt}/
│     ├─ mortis/{normal,excited,cold,doubt}/
│     └─ reference_texts.json
├─ sakiko/                      # 丰川祥子（桌面 + Bot）
│  ├─ character.json
│  ├─ role_card.json            # 桌面角色卡（与用户的关系）
│  ├─ role_card_bot.json        # Bot 群聊角色卡
│  ├─ tts/sakiko/               # GPT-SoVITS 权重与参考音频
│  ├─ rvc/                      # RVC 模型 sakiko.pth（暂无索引）
│  └─ live2d/341_jh_school_winter-2023/
├─ uika/                        # 三角初华（三角初音 / Doloris；桌面 + Bot）
│  ├─ character.json
│  ├─ role_card.json
│  ├─ role_card_bot.json
│  ├─ tts/uika/                 # GPT-SoVITS 权重与参考音频
│  └─ live2d/
│     ├─ 045_casual-2023/       # 模型本体（index.json + data/）
│     └─ 045_general/           # 共享动作/表情（index.json 用 ../045_general/ 引用）
├─ umiri/                       # 八幡海铃（Timoris；桌面 + Bot）
│  ├─ character.json
│  ├─ role_card.json
│  ├─ role_card_bot.json
│  ├─ tts/umiri/
│  └─ live2d/{046_casual-2023, 046_general}/
├─ nyamu/                       # 祐天寺若麦（喵梦 / Amoris；桌面 + Bot）
│  ├─ character.json
│  ├─ role_card.json
│  ├─ role_card_bot.json
│  ├─ tts/nyamu/
│  └─ live2d/{026_casual-2023, 026_general}/
├─ mana/                        # 纯田真奈（sumimi；桌面 + Bot）
│  ├─ character.json
│  ├─ role_card.json
│  ├─ role_card_bot.json
│  ├─ tts/mana/
│  └─ live2d/{018_sumimi, 018_general}/
├─ tomori/                      # 高松灯（MyGO!!!!! 主唱；桌面 + Bot）
├─ anon/                        # 千早爱音（MyGO!!!!! 节奏吉他；桌面 + Bot）
├─ taki/                        # 椎名立希（MyGO!!!!! 鼓手；桌面 + Bot）
├─ soyo/                        # 长崎爽世（MyGO!!!!! 贝斯；桌面 + Bot）
└─ rana/                        # 要乐奈（MyGO!!!!! 主音吉他；桌面 + Bot）
   # 以上 5 个 MyGO 角色包结构相同：
   # character.json + role_card.json + role_card_bot.json
   # live2d/{0xx_casual-2023, 0xx_general}/
   # rvc/<id>.pth + <id>.index（索引大文件以 *.partNNN 分片进私人仓库）
   # tts/<id>/（MyGO_<角色名>_v2pp.ckpt / .pth + ref_<id>.wav 参考音频）
```

> `uika` / `umiri` / `nyamu` 暂时没有 `emotions/` 情绪参考音频；它们的 RVC 模型 `characters/<id>/rvc/<id>.pth` 已随私人仓库提供（无 `.index`，RVC 会自动跳过缺失索引），在启动器里可直接选用。要同屏显示，需在 `.env` 的 `ACTIVE_CHARACTERS`（或启动器「角色」页）里勾选。
>
> `mana`（纯田真奈，sumimi；桌面 + Bot）：Live2D 来自同一社区仓库的 `018_sumimi/`（模型本体）与 `018_general/`（表情与动作），GPT-SoVITS 权重和参考音频来自本机桌面 `Mujica/纯田真奈/`。目前没有 `emotions/` 与 RVC 模型，`voices[].rvc` 仅为预留路径。
>
> Live2D 模型来自社区镜像 `beiqi7/live2d-mygo-mujica`（Bestdori 素材，仅限个人学习使用）：`0xx_casual-2023/` 是模型本体，`0xx_general/` 是共享动作与表情目录，两者必须放在同一父目录下（`index.json` 用 `../0xx_general/...` 相对引用）。`sakiko` 也补了 `035_general/`，她原有的 `341_jh_school_winter-2023/index.json` 同样引用 `../035_general/`。

> Live2D 模型（`live2d/`）随本私人仓库提交、不进分享包；GPT-SoVITS 权重（`tts/` 下 `.pth` / `.ckpt`）和 RVC 索引（`rvc/` 下 `.index`）以 90MB 分片（`*.partNNN`）随私人仓库提交，克隆后运行 `python scripts/voice_model_chunks.py restore` 合并并校验回原文件；RVC 模型 `.pth`（`rvc/`）直接随私人仓库提交；`emotions/` 在仓库内使用，分享包会排除。
>
> MyGO!!!!! 五位成员（`tomori` / `anon` / `taki` / `soyo` / `rana`）的 Live2D 来自同一社区仓库的 `036_casual-2023` / `037_casual-2023` / `038_casual-2023` / `039_casual-2023` / `040_casual-2023` 及对应 `*_general/` 目录；RVC 模型与索引来自桌面 `RVC语音模型/MYGO全员/`；GPT-SoVITS 权重来自桌面同名角色文件夹的 `MyGO_<角色名>_v2pp.ckpt` / `.pth`，参考音频由训练集里的语音转为 `ref_<id>.wav`，已在各自 `character.json` 中配置。

## `character.json` 字段（format: `character-v1`）

| 字段 | 说明 |
|---|---|
| `id` | 必须与目录名一致 |
| `name` | 显示名 |
| `aliases` | 名字/昵称列表（点名、触发用） |
| `accent_color` | 身份色（UI 小面积使用），如 `#5F7355` |
| `self_description` | 识图时的外观描述，如 `绿色长发的少女` |
| `desktop` | 桌面端配置（可空）：`role_card_path` / `world_book_path` / `preset_json_path` / `live2d`（`model_path`、`idle_motion`、`expressions`、`motions`）/ `voices[]` |
| `voices[]` | `id`、`display_name`、`default`、`trigger_keywords`、`rvc`（`model_path`=RVC 模型 `*.pth`、`index_path`=索引 `*.index`、`f0_up_key`、`speaker_id`、`f0_method`、`index_rate`、`rms_mix_rate`、`protect`、`filter_radius`、`base_tts`（edge-tts 基础音色 `voice`/`rate`/`pitch`/`volume`）；缺 `model_path` → 该语音不出声）、`gpt_sovits`（`gpt_model_path`=GPT 权重 `*.ckpt`、`sovits_model_path`=SoVITS 权重 `*.pth`、`ref_wav`、`prompt_text`、`prompt_lang`；可空 → 该语音不出声）、`emotion_ref_dir` |
| `bot` | QQ Bot 配置（可空）：`role_card_path`、`world_book_path`、`preset_json_path`、`base_prompt`、`trigger_keywords`、`switch_notice`、`supports_mortis_voice`、`force_voice`、`reply_mode`（`dialogue` / `narration`） |
| `agent` | Agent 工作模式：`role`（`lead` / `sub` / `companion`）、`tools`（白名单）、`model_profile`、`persona_note` |

## 添加新角色

1. 新建 `characters/<id>/character.json`（可复制现有包改字段，`id` 与目录名一致）。
2. 放入角色卡（`role-card-v1` JSON，参考 `characters/mutsumi/role_card.json` 的结构：核心身份 / 原作背景 / 性格与行为规则 / 说话风格 / 与用户的关系（桌面版）/ 示例对话 / 行为边界与反 OOC）、可选世界书/预设。
3. `desktop.live2d.model_path` 指向 Live2D 模型（`.moc` 或 `.moc3`），模型放 `characters/<id>/live2d/`（随私人仓库提交，不进分享包）。
4. 想让她出声：
   - **RVC（默认）**：仓库已为 `mutsumi` / `sakiko` / `uika` / `umiri` / `nyamu` 提供 `characters/<id>/rvc/<id>.pth`（暂无 `.index` 时 RVC 会自动跳过索引）。更换或新增模型时，把模型 `*.pth` 与可选索引 `*.index`（ASCII 文件名）放进 `characters/<id>/rvc/`，然后在启动器「语音 → 角色语音模型」里按角色/语音填模型文件（也可直接改 `character.json` 的 `voices[].rvc`）。`f0_up_key` 是变调半音；`base_tts.voice` 可单独覆盖全局 `EDGE_TTS_VOICE`。
   - **GPT-SoVITS**（可选切回）：权重放 `characters/<id>/tts/<voice_id>/`，在「角色语音模型」的 GPT-SoVITS 区填 `gpt_model_path`（`*.ckpt`）、`sovits_model_path`（`*.pth`）与参考音频/文本。若要把新权重提交进私人仓库，先运行 `python scripts/voice_model_chunks.py split` 生成 `*.partNNN` 分片（原始 `.pth` / `.ckpt` 被 `.gitignore` 忽略），克隆后再用 `restore` 合并。
   - 两处都留空则只显示、不出声（仍可文字聊天）。
5. 情绪音频放 `characters/<id>/emotions/<voice_id>/<emotion>/*.wav`，并在 `emotion_ref_dir` 指向对应目录。
6. 把 `<id>` 加进 `.env` 的 `ACTIVE_CHARACTERS`（或启动器「角色」页勾选）。

## 版权提醒

BanG Dream! 角色模型、语音参考音频、GPT-SoVITS 权重等素材**仅限个人学习使用，请勿公开传播或商用**。本仓库为私人仓库：`characters/*/live2d/` 的 Live2D 模型随 git 提交；GPT-SoVITS 权重以 `*.partNNN` 分片随 git 提交（克隆后运行 `python scripts/voice_model_chunks.py restore` 合并）；RVC 模型 `.pth`（`characters/*/rvc/`）随私人仓库提交，`.index` 索引以 `*.partNNN` 分片随私人仓库提交（克隆后运行 `python scripts/voice_model_chunks.py restore` 合并）。分享包脚本（`scripts/prepare_share.py`）仍会排除 `characters/*/live2d/`、`characters/*/tts/`、`characters/*/emotions/` 等目录。
