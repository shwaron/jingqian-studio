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
