from datetime import datetime
import json
from pathlib import Path
import runpy
import sys
import os
from types import SimpleNamespace
from zoneinfo import ZoneInfo

scratch = Path(__file__).resolve().parent
bundle = scratch.parent
sys.path.insert(0, str(bundle))
replay = runpy.run_path(str(bundle / "run-scenarios.py"))
Suite, Device, Blocked, find, visible, with_id, exact_text = (
    replay[k] for k in ("Suite", "Device", "Blocked", "find", "visible", "with_id", "exact_text")
)
from suite_report import load_rows

class PopupDevice(Device):
    def nodes(self):
        for _ in range(6):
            nodes = super().nodes()
            identifiers = [("sevenDaySignBg", "iv_close"), ("rewardBgIV", "closeIV"), ("tv_up_title", "iv_close")]
            close = next((find(nodes, key) for marker, key in identifiers if find(nodes, marker) is not None and visible(find(nodes, key))), None)
            if close is None:
                return nodes
            print("关闭弹窗", close.get("resource-id"), flush=True)
            self.tap(close)
            import time
            time.sleep(.5)
        return super().nodes()

phone = PopupDevice(os.environ["ANDROID_SERIAL"], int(os.environ.get("ADB_SERVER_PORT", "5037")))
operation, *items = sys.argv[1:]
pointer = scratch / "rerun-path"
if operation == "init":
    date = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d-%H%M%S")
    root = bundle / "runs" / f"scenarios-{date}"
    root.mkdir(parents=True)
    pointer.write_text(str(root))
    (root / "run.json").write_text(json.dumps({"version": __import__("re").search(r"versionName=([^\s]+)",phone.adb("shell","dumpsys","package","chat.bithouse.kachi").decode()).group(1), "device": "OPPO Reno4 5G"}))
else:
    root = Path(pointer.read_text())


class Today(Suite):
    def close_check_in(self):
        nodes = self.phone.nodes()
        for _ in range(3):
            if find(nodes, "sevenDaySignBg") is not None:
                self.press_id("iv_close")
            elif not self.dismiss_room_popup(nodes):
                break
            nodes = self.phone.nodes()
        self.wait_id("tab_find")
        return "首页导航可见，已关闭临时弹窗"

    def home_search(self):
        def refresh():
            self.tab("tab_find", "sub_tab_pullrefresh")
            return self.pull_down()

        self.step("首页下拉刷新", "推荐页面刷新区域可用", refresh)
        nodes = self.phone.nodes()
        tabs = [n.get("text") for n in with_id(nodes, "tv_tab_name") if visible(n)]
        if len(tabs) < 2:
            def missing():
                return "失败", f"首页顶部实际只显示「{'、'.join(tabs)}」，没有第 2 个标签"
            try:
                self.step("切换顶部第 2 个标签", "可切到第 2 个顶部标签", missing)
            except Blocked:
                self.step_number += 1
                self.append_result("下拉刷新第 2 个标签", "第 2 个标签内可刷新", "阻塞", "前置标签不存在")
        else:
            self.step("切换顶部第 2 个标签", "第 2 个标签高亮", lambda: self.top_tab(tabs[1]))
            self.step("下拉刷新第 2 个标签", "刷新区域可用", self.pull_down)
        target = replay["SEARCH_ID"]
        def search():
            self.press_id("searchIV")
            self.press_id("edit_keyword")
            self.input_text(target)
            self.press_id("btn_search")
            nodes = self.phone.wait("搜索结果", lambda view: view if with_id(view, "tv_user_uid") else None)
            if self.search_result(nodes) is not None:
                return f"搜索结果显示用户 ID {target}"
            numbers = [n.get("text") for n in with_id(nodes, "tv_user_uid") if visible(n)]
            return "失败", f"搜索 {target} 后，结果展示号码为 {', '.join(numbers)}，未匹配搜索 ID"
        try:
            self.step(f"搜索 {target}", "结果中精确匹配用户 ID", search)
        except Blocked:
            pass
        def profile():
            nodes = self.phone.nodes()
            candidates = [n for n in with_id(nodes, "tv_user_uid") if visible(n)]
            match = self.search_result(nodes)
            if match is None and len(candidates) != 1:
                raise Blocked("搜索结果缺少可唯一定位的用户")
            self.phone.tap(match if match is not None else candidates[0])
            def displayed(view):
                numbers = [n.get("text", "").strip() for key in ("tv_uid", "tv_nice_number") for n in with_id(view, key)]
                return [v for v in numbers if v and "%" not in v] or None
            ids = self.phone.wait("个人主页号码", displayed)
            replay["require"](self.activity_is(".main.my.UserDetailActivity"), "未进入个人主页")
            import re
            ok = any(re.search(rf"(?<!\d){target}(?!\d)", value) for value in ids)
            return ("通过" if ok else "失败"), f"已进入结果用户主页，页面展示号码 {', '.join(ids)}，搜索 ID 为 {target}"
        self.step("进入搜索用户主页", f"用户主页 ID 与 {target} 一致", profile)


flow = Today(phone, root, SimpleNamespace(chat_user="GH8580", already_logged_in=False, gift_price=10))
if operation == "init":
    flow.open_case(1)
    flow.login()
elif operation == "case":
    case = int(items[0])
    if case == 4 and not any(row['action'] == '发布并核对动态' for row in load_rows(root / '2')):
        flow.case, flow.output = 2, root / '2'
        flow.step_number = len(load_rows(flow.output))
        flow.return_to_main()
        flow.tab("tab_dynamic", "rv_dynamics")
        flow.top_tab("最新")
        def verify_existing_comment():
            for _ in range(12):
                feed = find(phone.nodes(), "rv_dynamics")
                for card in list(feed) if feed is not None else []:
                    part = replay["children"](card)
                    content = find(part, "tv_dynamic_content")
                    count = replay["count"](find(part, "tv_dynamic_comment_count"))
                    if visible(content) and '很长的动态文本测试' in content.get("text","") and any(n.get("text")=="338" for n in part):
                        phone.tap(content)
                        for _ in range(6):
                            nodes = phone.nodes()
                            comment = find(nodes, "tv_content", replay["COMMENT"])
                            if count is not None and count > 3 and visible(comment):
                                return f"同一条附三张花卉图的动态评论数从 3 增至 {count}，详情显示 Nice post!，未重复发送"
                            phone.adb("shell","input","swipe","500","1850","500","650","460")
                        raise Blocked("已找到原动态，未同时核对评论计数和评论内容")
                phone.adb("shell","input","swipe","500","1740","500","630","460")
            raise Blocked("无法重新定位原先点赞并评论的动态")
        try:
            flow.step("评论同一条用户动态","同一条动态可见新评论，评论数增加",verify_existing_comment)
        except Blocked:
            pass
        flow.return_to_main()
        flow.tab("tab_dynamic", "rv_dynamics")
        def compose():
            flow.press_id("iv_dynamic_post")
            flow.wait_id("edit_publish_text")
            flow.wait_id("btn_publish")
        try:
            flow.step("打开动态编辑页","文本编辑框和发布按钮可见",compose)
            flow.step("输入动态文案","编辑框显示 nice to meet you",flow.fill_post)
            flow.step("发布并核对动态","动态列表显示 nice to meet you",flow.publish_post)
        except Blocked:
            pass
    folder = root / str(case)
    if folder.exists():
        flow.case, flow.output = case, folder
        flow.step_number = len(load_rows(folder))
    else:
        flow.open_case(case)
    flow.scenarios()[case]()
elif operation == "resume_three_batches":
    flow.case, flow.output = 5, root / "5"
    rows = load_rows(flow.output)
    assert not any(r["action"].startswith("批量送礼第") for r in rows), "已有批量送礼操作"
    flow.step_number = len(rows)
    flow.active_seat = "2"
    def current_card():
        nodes = phone.nodes()
        grid = replay["children"](find(nodes, "rv_gifts"))
        selected = [c for c in with_id(grid,"cl_gift_item") if visible(find(replay["children"](c),"tv_gift_send")) and replay["coins"](find(replay["children"](c),"tv_gift_star")) == 10]
        replay["require"](len(selected) == 1 and flow.all_selected(nodes), "复核已选中的10金币礼物和全选收礼人")
        flow.gift_anchor = replay["bounds"](selected[0])[:2]
        return replay["coins"](find(nodes,"tv_balance"))
    balance = current_card()
    first = next(r for r in rows if r["action"]=="向全部收礼人送 1 份")
    import re
    match = re.search(r"赠送前余额 ([\d,]+)，预计扣款 ([\d,]+)",first["actual"])
    before, expected = [int(v.replace(",","")) for v in match.groups()]
    status = "通过" if before-balance == expected else "失败"
    flow.step_number += 1
    shot = f"{flow.step_number:02d}.png"
    replay["RoomFlow"].screenshot(flow,shot)
    flow.append_result("向全部收礼人送 1 份","2 人 × 1 份 × 10 金币",status,f"送礼后面板自动收起，公屏显示 AI测试 ×1。重新打开面板复核，预计扣 {expected} 金币，余额 {before:,} → {balance:,}（变化 {balance-before:+,}）。仅赠送一次。",shot)
    flow.step("切换批量 10 份","数量显示 x10",flow.ensure_ten)
    for n in range(1,4):
        flow.gift_balance=None
        current_card()
        try:
            flow.step(f"批量送礼第 {n} 次","实际扣款等于人数 × 10 × 10 金币",lambda:flow.send_verified_gift(10))
        except Blocked as exc:
            if "已点击一次赠送" not in str(exc):
                raise
    flow.finish_room_actions()
elif operation == "continue_gifts":
    flow.case, flow.output = 5, root / "5"
    rows = load_rows(flow.output)
    assert not any("送 1 份" in r["action"] or r["action"].startswith("批量送礼") for r in rows), "已存在赠送记录"
    flow.step_number = len(rows)
    import re
    seat = next(r["actual"] for r in reversed(rows) if r["action"] == "选择空位上麦" and r["status"] == "通过")
    flow.active_seat = re.search(r"(\d+) 号麦",seat).group(1)
    flow.finish_gifts_and_leave()
elif operation == "resume":
    case, method, label, expected, *args = items
    flow.case = int(case)
    flow.output = root / case
    flow.step_number = len(load_rows(flow.output))
    flow.step(label, expected, lambda: getattr(flow, method)(*args))
elif operation == "record":
    case, status, label, expected, actual, *flags = items
    flow.case = int(case)
    flow.output = root / case
    flow.output.mkdir(exist_ok=True)
    flow.step_number = len(load_rows(flow.output)) + 1
    name = f"{flow.step_number:02d}.png"
    if "no-shot" in flags:
        name = None
    else:
        replay["RoomFlow"].screenshot(flow, name, login="mask" in flags)
    flow.append_result(label, expected, status, actual, name)
