# 角色包（characters/）

每个角色一个文件夹：`characters/<id>/character.json`。桌面端用 `.env` 的 `ACTIVE_CHARACTERS=mutsumi,sakiko` 选择同屏角色（第一个为主角色），Bot 用 `characters/manifest.json` 的 `active`。

## `character.json` 字段（format: `character-v1`）

| 字段 | 说明 |
|---|---|
| `id` | 必须与目录名一致 |
| `name` | 显示名 |
| `aliases` | 名字/昵称列表（点名、触发用） |
| `accent_color` | 身份色（UI 小面积使用），如 `#5F7355` |
| `self_description` | 识图时的外观描述，如 `绿色长发的少女` |
| `desktop` | 桌面端配置（可空）：`role_card_path` / `world_book_path` / `preset_json_path` / `live2d`（`model_path`、`idle_motion`）/ `voices[]` |
| `voices[]` | `id`、`display_name`、`default`、`trigger_keywords`、`gpt_sovits`（`gpt_model_path`、`sovits_model_path`、`ref_wav`、`prompt_text`、`prompt_lang`；可空 → 该语音不出声）、`emotion_ref_dir` |
| `bot` | QQ Bot 配置（可空）：`role_card_path`、`world_book_path`、`preset_json_path`、`base_prompt`、`trigger_keywords`、`switch_notice`、`supports_mortis_voice`、`force_voice`、`reply_mode`（`dialogue` / `narration`） |
| `agent` | Agent 工作模式：`role`（`lead` / `sub` / `companion`）、`tools`（白名单）、`model_profile`、`persona_note` |

## 添加新角色

1. 新建 `characters/<id>/character.json`（可复制现有包改字段）。
2. 放入角色卡（JSON，见 `role_card_v1` 格式）、可选世界书/预设。
3. `desktop.live2d.model_path` 指向 Live2D 模型（`.moc` 或 `.moc3`），模型文件放 `characters/<id>/live2d/`（该目录不进 git / 不进分享包）。
4. 想让她出声：在 `voices[]` 里填 GPT-SoVITS 权重与参考音频；不填则只显示、不出声。
5. 把 `<id>` 加进 `.env` 的 `ACTIVE_CHARACTERS`（或启动器「角色」页勾选）。

## 版权提醒

BanG Dream! 角色模型、语音参考音频、GPT-SoVITS 权重等素材**仅限个人学习使用，请勿公开传播或商用**。分享包脚本会排除这些目录；`若叶睦/`、`墨提斯/`、`338_casual-2023/`、`characters/*/live2d/` 不会进入分享包或 git。
