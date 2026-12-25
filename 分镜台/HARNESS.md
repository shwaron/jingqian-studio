# 镜前智能体接口

用启动工作台的同一个 Python 环境，在 `分镜台` 目录运行下列命令。Windows 若未激活虚拟环境，请把 python 换成 `..\.venv\Scripts\python.exe`。

```powershell
python -X utf8 harness.py doctor
python -X utf8 harness.py config
python -X utf8 harness.py list
python -X utf8 harness.py schema studio_preview
```

将 config 的输出合并进 MCP 客户端配置。该配置使用本机绝对路径，请勿提交到 Git。MCP 用 stdio 启动，审阅链接随本机工作台端口生成，默认端口为 18736。

## 送审第一镜

运行以下示例会创建名为 demo 的本地项目并提交一份待审稿，不会生成视频。已存在同名项目时请换新编号。临时验证可直接运行 `python check_example.py`。

```python
import board, harness

story = board.read(board.ROOT / 'examples' / '首稿一镜.json')
state = harness.studio_create('demo', title=story['title'], idea=story['idea'])
args = dict(project='demo', version=state['version'], story=story)
print(harness.studio_preview(**args)['generation'])
print(harness.studio_propose(**args, label='第一班车 · 第一稿')['humanReview'])
```

打开输出的链接检查并采纳草案。在工作台补齐站长、站台、信号旗三张参考图及 K00、K01 两张关键帧。预览和采纳后都应重读版本。

## 智能体操作顺序

1. 先调 `studio_list`、`studio_status`。按需查 `studio_shot`、`studio_assets` 和 `studio_graph`。状态字段 generation 汇总每镜图数。单镜的 shot.inputPlan 解释自动选择和排除原因，inputs.images 按上传顺序编号，inputReview 是人工审核链接。
2. 使用 `studio_preview` 校验修改，再用相同版本调用 `studio_propose`。把 humanReview 链接交给创作者。完整稿用 story，局部修改用 changes。图片放入项目 inbox 并用 `studio_stage_png` 送审。用 `studio_proposal` 查看反馈。
3. 例如将第一镜改为只带角色和场景的多图参考，changes 用 `[{"target":"generation","shot":"S01","values":{"mode":"reference","keys":["keeper","platform"]}}]`。把 values 换为 `{"mode":"frames"}` 可切换首尾帧，`{"mode":"auto"}` 恢复自动选择。
4. `waiting_for_tail` 只提供接点预览。全片分镜审核通过后，`studio_packet` 才能交付当前可制作镜头的有序输入。付费前需重新核对实际图片。分镜审核和实片验收由创作者完成。可灵批次只有收到工作台单独的一次性授权才可执行。

完整输入结构见[一镜示例](examples/首稿一镜.json)。CLI 可用 `python -X utf8 harness.py call 工具名 --json '@参数.json'` 传入参数。

## 修改导演详单

`studio_director_sheet` 可读全片，也可传 `shot="S01"` 只看一镜的分段、调度、台词和相邻接点。工作台里的「导演」页与 CLI、MCP 和 HTTP 接口共用工作稿。修改前读 `studio_status`，用完整版本号预览。下例假定你已采纳上面的《第一班车》草案。

```python
import harness

call = harness.run_tool
state = call("studio_status", {"project": "demo"})
args = dict(project="demo", version=state["version"], changes=[
    dict(target="beat", shot="S01", number=2,
         values={"action": "右手举到肩膀上方，手腕先停，红旗晚半拍展开。"})
])
preview = call("studio_preview", {**args, "include_prompts": True})
print(preview["direct"], preview["relay"], preview["issues"])
print(preview["prompts"]["S01"])
```

- 需创作者选稿时，调用 `call("studio_propose", {**args, "label": "举旗动作"})`，把 `humanReview` 交给创作者。仅在已获直接编辑委托时，改用 `call("studio_write", {**args, "preview_id": preview["previewId"], "label": "举旗动作"})`。直接保存会留存旧版本，不会触发生成或代审。
- `beat`、`line`、`voice` 的序号从 1 开始。`dialogue` 同时替换等长的 `lines` 和 `voices`。`direction` 可设置表演和摄影，Seedance 的 `multiShot` 用于段内分镜。`format` 可设置 `ratio`、`resolution` 和 `generate_audio`。`adaptive` 沿用竖屏处理。
- 收到 `STALE_VERSION` 或 `STALE_PREVIEW` 时重读状态，核对改动、原图和意见后重新预览。文件内容变化也可能导致预览失效。

## 批量原画和角色试听

先把 PNG 放进项目的 `inbox`。候选图共用同一版本，映射表的键使用角色、场景、道具编号或关键帧编号。以下调用只添加候选，不替换原画。

```python
import harness

state = harness.studio_status("demo")
art = dict(project="demo", version=state["version"],
           files={"keeper": "keeper.png", "K00": "start.png"})
trial = harness.studio_preview_artwork(**art)
print(trial["pictures"])
result = harness.studio_stage_artset(**art, preview_id=trial["previewId"])
print(result["humanReview"])
```

角色试听可给上例的 `art` 增加 `auditions={"keeper": "voice.wav"}`，两次调用保持一致。WAV 须为 16 位 PCM，单声道或双声道，时长 0.2 至 20 秒，文件不超过 4 MB。试听不训练声线，也不把音频交给生成模型。`studio_write_artwork` 仅用于明确委托的直接配图，候选送审用 `studio_stage_artset`。

## 本地 HTTP 编辑接口

`GET /api/harness/v1/schema` 可查看当前开放工具及其 JSON Schema。`POST /api/harness/v1/{工具名}` 的请求体是该工具的 JSON 参数对象，使用 `application/json`，上限 2 MB。HTTP 编辑接口不开放审批、远程生成、付费执行或发布。

独立进程默认无法通过 HTTP 写入。要使用它，请在启动工作台前，将 `JINGQIAN_HARNESS_TOKEN` 设为独立的随机值，使用 32 至 256 个可见 ASCII 字符，供受信任的本机客户端与工作台进程共享。不要复用生成服务的密钥。CLI 和 MCP 不需要 HTTP 令牌。下例在 `分镜台` 目录中运行。

```python
import os
import requests
import workflow

with requests.Session() as client:
    client.trust_env = False
    client.headers["Authorization"] = "Bearer " + os.environ["JINGQIAN_HARNESS_TOKEN"]
    result = client.post(workflow.web_origin() + "/api/harness/v1/studio_status",
                         json={"project": "demo"}, timeout=15, allow_redirects=False)
    result.raise_for_status()
    print(result.json()["next"])
```

发生错误时检查 `code`、`error` 和可选的 `fields`。403 表示连接未获授权，404 表示该操作未开放，409 表示项目或版本冲突，422 表示参数或内容需要修改。`check_director_api.py` 使用临时项目与回环端口验证编辑流程。

## 可灵 4.5 的生成与剪辑

可灵自动队列要求已安装 Codex CLI、已启用并授权中国区可灵插件。插件负责登录。镜前保留内部工作稿标识 `kling/manual-4.5-preview`，实际插件请求使用 `kling-video-v4_5_preview`。本仓库不接收可灵开放平台密钥。可灵 4.5 使用竖屏、480p、原声样片，时长还受工作台单镜范围和插件返回规格限制。

1. `studio_kling_check()` 联网检查插件、权限和余额，不提交图片。`studio_status(project)` 读取本地版本。首镜需要 K00，后续接力取前一镜实片末帧。首尾帧模式额外上传一张目标图。请核对原图和分镜后再进入下一步。
2. 分镜全部通过后，调用 `studio_kling_plan(project, version, shots=["S01"])` 预览从下一镜开始的连续批次。把 `humanReview` 链接交给创作者本人，逐镜核对提示词、时长、图片和预计消耗。估算依据为历史费率，实际扣点以插件和账单为准。
3. 创作者若选择立即生成，智能体只查进度。若选择「仅授权给 Harness」，确认 `studio_kling_status(project)` 返回 `approved` 后，才用相同批次的 `confirmation` 执行一次 `studio_kling_run(project, version, confirmation, background=True)`。后台执行要求工作台正在运行。修改输入或审核记录后须重新核对授权。
4. 中断后先查 `studio_kling_status`。有任务编号时用 `studio_kling_resume(project, version, shot)` 同步已有任务。没有编号且受理状态不明时先核实账单，禁止重复提交。恢复不会自动续拍下一镜。
5. 所有实片验收通过后，先查 `studio_kling_edit_plan(project, version)`，再用 `studio_kling_edit(project, version, cuts=[{"shot":"S01","inMs":250,"outMs":4750}], subtitles=True)`。示例保留五秒原片中间的 4.5 秒。省略 `cuts` 使用默认接点，原声同步裁切，字幕需核对。不同帧率的实片不能直接混剪。

## 用 Seedream 生成原画

在「资产库」选中角色、场景、道具或关键帧，点击「Seedream 生图」。可以修改这次的文字要求，核对单张价格并确认后才向火山方舟发送。只发文字，预览图不上传。模型默认 Seedream 5.5，可改为 5.0 Pro 或 Flash。角色与道具用 1536 × 1536，竖屏关键帧和场景用 1152 × 2048，横屏用 2048 × 1152。

1. 为角色核对面部、服装和轮廓。为关键帧核对前镜落幅、下镜起幅、接点光线和出场状态。保留必须一致的细节。纯文字生成仍可能出现造型差异。
2. 等待草案箱出现结果，对照原图决定采纳或退回。请逐张处理，采纳后其他基于旧版本的草案会过期。更换参考图及关键帧后按新版本重新审核。超时先核对方舟控制台，不要重复提交。
3. 工作台保留方舟返回的 PNG 原始字节，按 SHA-256 在项目的 seedream/originals 目录记录来源。在「生成方案 → 核对人像素材来源」中检查复用期限。日期仅为本机估计，工作台无法核验方舟账号是否一致。旧图不会因更换模型而获得来源记录。
4. 按[方舟肖像素材说明](https://console.volcengine.com/ark/region:cn-beijing/docs/seedance-portrait-asset-guide)，指定模型在同一方舟账号下近 30 天的文生图原件可用于人脸输入信任。图生图、二次编辑或本地抽帧不能按该规则推定。涉及真人须使用已授权素材。平台仍审核输出。详见[图片生成接口](https://console.volcengine.com/ark/region:cn-beijing/docs/image-generation-api)和[计费说明](https://console.volcengine.com/ark/region:cn-beijing/docs/model-pricing)。

Harness 用 `studio_seedream(project, key)` 只读预览参数、预估费用和 `humanReview` 链接。key 可用角色编号或 K00 等，model 可传完整模型 ID。自定义 prompt 仅供本地试算，不写入链接，请在工作台确认最终文字。付费生图、采纳图片、审核分镜和生成视频分别操作。

## Seedance 原声

新建项目默认开原声，已有项目沿用原设置。用 studio_preview 预览整集变更，再用 studio_propose 送审。changes 可传以下内容。

~~~json
[{"target":"audio","values":{"generate_audio":true}}]
~~~

检查 studio_shot 返回的 inputs.settings.generate_audio 和逐镜提示词。保留角色绑定，标明口型、画外、背身或内心独白。静帧预演无声。模型不能保证跨镜音色和断句一致，须在验收前试听。全片合成默认保留原声。可灵 3.0 无声交接与 4.5 原声样片是两套独立流程。


## 角色取音与批次

shot.inputPlan 给出画面基础方案。请以 studio_shot 的 inputs.mode、inputs.prompt、inputs.images、inputs.audio、inputs.extracts 核对实际输入和取音时间。尚未生成的声音只有计划，文件和哈希来自实片。引用声音时使用全能参考。studio_packet 只返回当前可交接的单镜，包含参考 WAV 路径。批量任务须由用户在工作台明确确认，临时候选仅在本批次内接力，studio_status.queued 显示后续待处理的候选。只有人工验收才计入已通过的实片。

## 尾帧接力与短视频检查

在生成方案中选「调整模式与图片 → 尾帧接力」，或向 studio_preview 传入一次分镜变更。采用新版本仍需审核。旧版本沿用原选项。

```json
{"target":"generation","shot":"S02","values":{"mode":"relay","keys":[]}}
```

- 全部镜头都用 relay 时，只需计划开头图 K00。下一镜要等上一镜有真实尾帧才会就绪。可以选择额外资产，编号从图片 2 开始。只传一张图时用 first_frame，带资产或角色声线时用全能参考，起幅可能偏移。需要控制落点时在该镜选首尾帧或全能参考，补它的目标图即可。完整静帧预演仍需所有静帧。
- 实片优先使用方舟返回的原始尾图。没有原件的旧片或导入片使用本机抽帧。新实片保留末尾六帧做动作检查，不上传这六张截图。含脸原件的适用范围见[方舟说明](https://console.volcengine.com/ark/region:cn-beijing/docs/seedance-portrait-asset-guide)。模型能力见[生成接口说明](https://console.volcengine.com/ark/region:cn-beijing/docs/create-video-generation-task-api)。
- studio_status.requiredFrames 列出必备计划图。studio_shot 在接力模式返回 inputs.last=null，按 inputs.images 的顺序核对。studio_status.speech.rows 按每镜台词区间的并集计算留白，建议每镜 1–2 秒。纯动作镜不纳入，计算依据是剧本时间。实片对白可能提前或拖后。
- 在「剪辑 → 台词与节奏」点「本地核对原声」。可选转写依赖为 sherpa-onnx 和 sherpa-onnx-core，本机验证的版本均为 2.0.4。将[中文模型](https://huggingface.co/csukuangfj/sherpa-onnx-zipformer-ctc-zh-int8-2025-07-03)的 model.int8.onnx 和 tokens.txt 放在仓库根目录 .studio-asr，或把 JINGQIAN_ASR_DIR 指定为模型目录。安装后重启。转写只读本机已下载的实片，逐条差异可回听。识别可能漏掉语气词或混淆同音字，不能凭差异自动判定重拍。结果保存在对应片段的 speech.json，不更改验收状态。
- 已有的 MP4 放到当前项目的 `inbox`。通过 CLI 或 MCP 调用 `studio_add_screener`，传入 `project`、完整 `version`、`filename` 和 `sha256`。在 `studio_status.screeners` 回读。审看片与正式导出分开，不参与逐镜接力或验收。
- 可选命令行剪辑工具 `python pacecut.py picture.mp4 native.wav titles.ass plan.json output_folder` 使用 24 fps 无字竖屏素材和工作台 ASS。输出目录需为新目录。剪辑表是按序排列的 [源段结束帧（不含）, 成片保留帧数, 本段音频起点相对帧数]，例如 `[[72,48,12],[120,48,0]]`。第一段把 72 帧画面压到 48 帧，音频从第 12 帧起保留 48 帧，第二段不变。原声不变速，字幕重新计时。先确认保留区间覆盖完整台词，特别注意口型和敲门等同步动作。
