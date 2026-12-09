# Kachi Android 真机场景测试

本目录整理自 2026 年 12 月 9 日 OPPO Reno4 5G 的五场景复测。自动化通过 ADB 操作 Kachi Dev，适配竖屏 1080 × 2400。测试会在指定账号下实际发表评论、发布动态、发送私聊图片和赠送礼物。

| 场景 | 操作 |
| --- | --- |
| 首页 | 使用第二个 Google 账号登录，关闭签到等可跳过的弹窗，刷新两个顶部标签，搜索 207350164 并核对个人主页 |
| 动态 | 点赞、评论同一条动态，发布 nice to meet you 并核对列表 |
| 语音房列表 | 刷新列表，进入房间榜和友谊榜，返回并刷新三个顶部标签 |
| 私聊 | 进入指定会话，发送文字、表情、按相册顺序选中的第 9 张本地图片，查看对方主页 |
| 语音房内 | 进入刷新后第一间房，上麦，全选收礼人并选择单价 10 金币的礼物，先各送 1 份，再各送 10 份共 3 次。核对每笔面板余额后换麦、发言、退房 |

## 运行

需要 Python 3.9+、PATH 中的 adb、已安装 Kachi Dev 的测试手机，并已在手机上允许 USB 调试。登录测试从 App 登录页开始，手机上的 Google 选择器需有两个账号。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
adb devices -l
export ANDROID_SERIAL='替换为测试手机序列号'
python run-scenarios.py --device "$ANDROID_SERIAL" --port 5037 --gift-price 10
```

用 `--scenario 1 3` 选择场景，用 `--chat-user 昵称` 指定已有会话。处于登录后的主界面时可以加 `--already-logged-in`。入口遇到阻塞会保存截图并记录后续场景状态。12 月 9 日额外使用了逐步执行和现场复核脚本，见 `replay/dec9.py`。其中的评论复核、批量送礼续跑与当天的页面和账目相关，命令会实际操作手机。

## 报告

每次执行生成独立目录，包括 run.json、各场景 steps.jsonl、截图和 HTML 汇总。下列命令将已有执行记录和截图整理为 Word，合并同名操作，按记录标红失败和阻塞步骤。

```sh
python build-report.py path/to/run report.docx
```

`verify-report.py RUN DOCX RENDER_DIR` 可校验标题、每条结果的颜色、截图数量和渲染页。渲染目录应包含 PDF 和从 1 开始编号的 page-N.png。

## 飞书

`feishu/` 包含飞书云盘导入 Word、核对在线截图、给本人自聊发送提醒的浏览器脚本。使用已登录的 ego-browser 任务空间，在云盘页执行 import-word，在报告页执行 check-images，在本人自聊页执行 send-reminder。

```sh
python feishu/run.py import-word /path/to/local-config.json
```

本地 JSON 的 space 和 page 对应任务空间与页签。导入动作还需要 file（Word 绝对路径），提醒动作需要 url（本次飞书文档链接）和 body（提醒正文）。
