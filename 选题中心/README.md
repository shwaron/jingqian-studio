# 选题中心

本目录提供公开榜单采集、候选整理、十条选题校验和本地 HTML 日报。工作台也可以直接从自拟故事开始。

在本目录使用已安装工作台依赖的 Python 环境。上游项目单独下载，以下版本与本次集成使用的接口对应，各自许可证见上游仓库。

```powershell
python -m pip install "SQLAlchemy>=2,<3"
git clone https://github.com/sansan0/TrendRadar.git upstream/TrendRadar
git -C upstream/TrendRadar checkout c4dd6063814018585399bcbc3d1a3d06c02bc7aa
git clone https://github.com/fxbin/TopicEye.git upstream/TopicEye
git -C upstream/TopicEye checkout 529bb6fa29b85ff93046ee2f2704b1eda284cb6c
git clone https://github.com/garycaogan/gary-intel-radar.git upstream/gary-intel-radar
git -C upstream/gary-intel-radar checkout eb430f6f9b4cd256c3f6d243a51eb37b6383fad5
python -X utf8 collect.py
```

按[每日编辑流程](每日编辑流程.md)审核来源、撰写当天的 picks.json，再执行 `python -X utf8 publish.py`。日报保存在 archive，可从工作台选题立项。榜单可用性取决于第三方服务。

Windows 可选择运行一次 `schedule.ps1`，注册当前用户每天 07:40 的采集任务。注册前先确认 python.exe 来自已安装上述依赖的环境。定时编辑和消息推送需自行配置。可选的网页测试 verify.py 需要 Playwright 和 Chrome。
