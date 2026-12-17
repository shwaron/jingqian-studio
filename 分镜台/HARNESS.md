# 镜前智能体接口

用启动工作台的同一个 Python 环境，在 `分镜台` 目录运行下列命令。Windows 若未激活虚拟环境，请把 python 换成 `..\.venv\Scripts\python.exe`。

```powershell
python -X utf8 harness.py doctor
python -X utf8 harness.py config
python -X utf8 harness.py list
python -X utf8 harness.py schema studio_preview
```

将 config 的输出合并进 MCP 客户端配置。该配置使用本机绝对路径，请勿提交到 Git。MCP 用 stdio 启动，审阅链接需要工作台在 18736 端口运行。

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
4. `waiting_for_tail` 只提供接点预览。全片分镜审核通过后，`studio_packet` 才能交付当前可制作镜头的有序输入。付费前需重新核对实际图片。智能体工具不代为审批、提交付费生成或验收实片。

完整输入结构见[一镜示例](examples/首稿一镜.json)。CLI 可用 `python -X utf8 harness.py call 工具名 --json '@参数.json'` 传入参数。

## 用 Seedream 生成原画

在「资产库」选中角色、场景、道具或关键帧，点击「Seedream 生图」。可以修改这次的文字要求，核对单张价格并确认后才向火山方舟发送。只发文字，预览图不上传。模型默认 Seedream 5.5，可改为 5.0 Pro 或 Flash。角色与道具用 1536 × 1536，竖屏关键帧和场景用 1152 × 2048。

1. 为角色核对面部、服装和轮廓。为关键帧核对前镜落幅、下镜起幅、接点光线和出场状态。保留必须一致的细节。纯文字生成仍可能出现造型差异。
2. 等待草案箱出现结果，对照原图决定采纳或退回。请逐张处理，采纳后其他基于旧版本的草案会过期。更换参考图及关键帧后按新版本重新审核。超时先核对方舟控制台，不要重复提交。
3. 工作台保留方舟返回的 PNG 原始字节，按 SHA-256 在项目的 seedream/originals 目录记录来源。在「生成方案 → 核对人像素材来源」中检查复用期限。日期仅为本机估计，工作台无法核验方舟账号是否一致。旧图不会因更换模型而获得来源记录。
4. 按[方舟肖像素材说明](https://console.volcengine.com/ark/region:cn-beijing/docs/seedance-portrait-asset-guide)，指定模型在同一方舟账号下近 30 天的文生图原件可用于人脸输入信任。图生图、二次编辑或本地抽帧不能按该规则推定。涉及真人须使用已授权素材。平台仍审核输出。详见[图片生成接口](https://console.volcengine.com/ark/region:cn-beijing/docs/image-generation-api)和[计费说明](https://console.volcengine.com/ark/region:cn-beijing/docs/model-pricing)。

Harness 用 `studio_seedream(project, key)` 只读预览参数、预估费用和 `humanReview` 链接。key 可用角色编号或 K00 等，model 可传完整模型 ID。自定义 prompt 仅供本地试算，不写入链接，请在工作台确认最终文字。付费生图、采纳图片、审核分镜和生成视频分别操作。
