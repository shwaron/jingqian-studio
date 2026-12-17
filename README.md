# 镜前 · Jingqian Studio

在本机管理 AI 短剧的分镜、素材和审核。镜前把每个角色、场景和道具绑定到具体镜头，列出每次生成会用到的图片和提示词。创作者可以在浏览器里调整方案，智能体可以通过 MCP 或命令行提交草案。

```mermaid
flowchart LR
    A[自拟故事或热点选题] --> B[剧本与表演分段]
    B --> C[绑定角色、场景和道具]
    C --> D{逐镜选择}
    D --> E[全能参考]
    D --> F[首尾帧]
    E --> G[人工审核]
    F --> G
    G --> H[确认费用或手动制片]
    H --> I[实片抽帧与验收]
    I -->|传递真实尾帧| C
    I --> J[剪辑与字幕]
```

## 本地启动

建议使用 Python 3.13 和较短的工作路径。以下命令在 Windows PowerShell 中运行。视频预演、抽帧、合成另需在 PATH 中安装 FFmpeg 和 FFprobe。

```powershell
git clone https://github.com/shwaron/jingqian-studio.git
cd jingqian-studio
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r 分镜台/requirements-harness.txt
.\.venv\Scripts\python.exe -X utf8 分镜台/check_example.py
.\.venv\Scripts\python.exe -X utf8 分镜台/app.py --open
```

打开 [本地工作台](http://127.0.0.1:18736/)，点「创建项目」并选择「自拟故事」。可先按 [Harness 手册](分镜台/HARNESS.md) 将一镜示例送进草案箱。源码仓库不含成片和剧集素材，缺图提示会在你补齐 PNG 后解除。

## 生成原画

在资产库选择「Seedream 生图」，核对纯文字输入与费用后提交单图。生成结果先进入草案箱，采纳后进入新版本。可用同一方舟账号的近期原件衔接 Seedance。详见 [Seedream 操作与人像素材限制](分镜台/HARNESS.md#用-seedream-生成原画)。用 `python -X utf8 分镜台/check_seedream.py` 可离线验证流程。

## 如何控制连续性

| 模式 | 传入 Seedance 的图片 | 适用情况 |
| --- | --- | --- |
| 全能参考 | 起止构图参考和本镜选中的设定原图 | 保持人物造型、场景与物件特征 |
| 首尾帧 | 起始帧和目标尾帧 | 遮幅、人物退出、匹配转场 |

自动选择依据分镜绑定和转场规则。两种模式都取上一镜已验收实片的末帧。全能参考下起止画面可能偏离预设。验收页展示采样帧与像素差，人物身份、手势及场景仍需人工判断。当前版本不含自动语义审片或视频修复。

## 使用边界

- 分镜编辑与审核可以在本地进行。导演助理依赖另行配置的 Codex CLI。启用云端工具会将相应内容发送给服务商。
- 方舟直连从服务进程的 `ARK_API_KEY` 环境变量读取密钥。选定模型需有相应权限。审核与付费提交分开，未配置密钥时可手动导出素材并导入视频。可灵使用手动工作流。
- 项目保存在 `分镜台/projects/`，提交前请检查文件清单。服务只监听本机回环地址，请勿暴露到公网。
- [选题中心](选题中心/README.md) 为可选模块。采集、编辑、发布日报各自独立，需要单独配置上游依赖和调度。

[导演工作流](分镜台/导演工作流.md) · [智能体接口](分镜台/HARNESS.md) · [参考实现](分镜台/参考项目.md) · [Lucide 图标许可](分镜台/web/lucide-LICENSE.txt)
