#!/usr/bin/env python3
"""Run the five recorded Kachi Dev Android QA scenarios."""

import argparse
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from suite_report import NAMES, load_rows, write_report

HERE = Path(__file__).resolve().parent
COMMON = runpy.run_path(str(HERE / "room-flow-extended.py"))
Device, RoomFlow, UiError = (COMMON[name] for name in ("Device", "RoomFlow", "UiError"))
require, find, children, with_id, bounds, coins, exact_text = (
    COMMON[name] for name in ("require", "find", "children", "with_id", "bounds", "coins", "exact_text")
)
GIFT = "测试123"
COMMENT = "Nice post!"
POST = "nice to meet you"
DIRECT_TEXT = "Hello! This is a Kachi chat test."
ROOM_TEXT = "Hello! Kachi room QA test."
SEARCH_ID = "207350164"


def visible(node):
    if node is None or len(bounds(node)) != 4:
        return False
    left, top, right, bottom = bounds(node)
    return right > left and bottom > top


def count(node):
    value = re.search(r"[0-9]+", node.get("text", "")) if node is not None else None
    return int(value.group()) if value else None


def exact_uid(node, uid):
    return node is not None and re.search(rf"(?<!\d){re.escape(uid)}(?!\d)", node.get("text", "")) is not None


class Blocked(UiError):
    pass


class PopupDevice(Device):
    """Close optional reward, check-in and level notices as soon as they appear."""

    def nodes(self):
        for _ in range(6):
            nodes = super().nodes()
            for marker, close_id in (("sevenDaySignBg", "iv_close"), ("rewardBgIV", "closeIV"),
                                     ("tv_up_title", "iv_close")):
                button = find(nodes, close_id)
                if find(nodes, marker) is not None and visible(button):
                    self.tap(button)
                    time.sleep(.5)
                    break
            else:
                return nodes
        return super().nodes()


class Suite(RoomFlow):
    def __init__(self, phone, root, args):
        super().__init__(phone, root)
        self.root = root
        self.args = args
        self.case = 0
        self.step_number = 0
        self.extra = []
        self.post_text = None
        self.gift_price = getattr(args, "gift_price", 1)
        self.gift_anchor = None
        self.gift_balance = None

    def screenshot(self, name, *, login=False):
        if name in ("11-before.png", "19-before.png"):
            name = "送礼前.png"
        name = f"{self.step_number:02d}-{name}"
        result = super().screenshot(name, login=login)
        self.extra.append(result)
        return result

    def append_result(self, label, expected, status, actual, shot=None, extra=()):
        with (self.output / "steps.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(dict(step=self.step_number, action=label, expected=expected,
                                      status=status, actual=actual, file=shot, extra=list(extra)),
                                 ensure_ascii=False) + "\n")
        write_report(self.root / "测试汇总.html", [self.root])
        print(f"{self.case}/{self.step_number:02d} {status} {label} | {actual}", flush=True)

    def step(self, label, expected, action, *, login=False):
        self.step_number += 1
        self.extra = []
        try:
            value = action()
            status, actual = value if isinstance(value, tuple) else ("通过", value or expected)
        except Blocked as exc:
            status, actual = "阻塞", str(exc)
        except Exception as exc:
            status, actual = "失败", str(exc) or type(exc).__name__

        shot = f"{self.step_number:02d}.png"
        try:
            super().screenshot(shot, login=login)
        except (UiError, subprocess.SubprocessError, OSError) as exc:
            shot = None
            actual = f"{actual}。截图失败：{exc}"
            status = "失败" if status == "通过" else status
        self.append_result(label, expected, status, actual, shot, self.extra)
        if status in ("失败", "阻塞"):
            raise Blocked(actual)

    def open_case(self, index):
        self.output = self.root / str(index)
        self.output.mkdir()
        self.case = index
        self.step_number = 0

    def run_all(self, scenarios):
        for offset, index in enumerate(scenarios):
            self.open_case(index)
            try:
                if offset == 0:
                    self.login()
                self.scenarios()[index]()
            except Blocked:
                for remaining in scenarios[offset + 1:]:
                    self.open_case(remaining)
                    self.step_number = 1
                    self.append_result("场景未开始", NAMES[remaining], "阻塞", "前序场景未通过，页面状态待确认")
                return 1
        return int(any(row["status"] == "待复核" for case in scenarios for row in load_rows(self.root / str(case))))

    def scenarios(self):
        return {1: self.home_search, 2: self.dynamic, 3: self.rankings, 4: self.direct_chat, 5: self.voice_room}

    def login(self):
        def check_device():
            info = self.phone.adb("shell", "wm", "size").decode()
            dimensions = re.findall(r"(\d+)x(\d+)", info)
            if not dimensions or dimensions[-1] != ("1080", "2400"):
                raise Blocked("本入口的坐标适配 1080 × 2400 竖屏真机")
            if self.args.already_logged_in:
                if not self.activity_is(".main.MainActivity"):
                    raise Blocked("请把已登录的 Kachi 停在主界面")
            elif not self.activity_is(".login.LoginActivity"):
                raise Blocked("请把 Kachi 停在登录页，或确认测试会话后使用 --already-logged-in")
            return "真机坐标和起始页已确认"

        self.step("检查起始页面", "真机处于兼容分辨率及预期起始页", check_device, login=True)
        if not self.args.already_logged_in:
            self.step("打开 Google 登录", "显示 Kachi 账号选择器", self.google_login, login=True)

            def select_account():
                try:
                    return self.pick_second_account()
                except UiError as exc:
                    raise Blocked(f"第二个 Google 账号未进入首页。{exc}") from exc

            self.step("选择第二个 Google 账号", "进入 Kachi 主界面", select_account, login=True)
        self.step("处理首页弹窗", "首页底部导航可见", self.close_check_in)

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


    def tab(self, identifier, marker):
        self.select_tab(identifier)
        self.wait_id(marker)

    def top_tab(self, label):
        nodes = self.phone.nodes()
        node = find(nodes, "tv_tab_name", label)
        if not visible(node):
            tabs = [n for n in with_id(nodes,"tv_tab_name") if visible(n)]
            if find(nodes, "rv_dynamics") is not None:
                positions = {"最新": 1}
            elif find(nodes, "party_container") is not None:
                positions = {"关注": 0, "推荐": 1, "交友": 2}
            else:
                positions = {"推荐": 0}
            index = positions.get(label, len(tabs))
            if index < len(tabs):
                node = tabs[index]
                label = node.get("text")
        require(visible(node), f"未找到顶部标签「{label}」")
        x1, y1, x2, _ = bounds(node)
        # The dev heartbeat overlay covers the middle of some top tabs.
        self.phone.tap_xy((x1 + x2) // 2, y1 + 10)
        self.phone.wait(f"顶部「{label}」已选中", lambda view: any(
            n.get("text") == label and (n.get("selected") == "true" or
                                      (visible(n) and bounds(n)[1] == 155))
            for n in with_id(view, "tv_tab_name")
        ))

    def pull_down(self, require_rooms=False):
        self.wait_id("sub_tab_pullrefresh")
        self.phone.swipe_down(540, 435, 1510)
        time.sleep(1.5)
        if require_rooms:
            self.phone.wait("刷新后的第一张房间卡片", self.room_card)
            return "已下拉并读到房间卡片"
        self.wait_id("sub_tab_pullrefresh")
        return "已下拉，刷新区域可见"

    def input_text(self, text):
        self.phone.adb("shell", "input", "text", text.replace(" ", "%s"))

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
        target = SEARCH_ID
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
            require(self.activity_is(".main.my.UserDetailActivity"), "未进入个人主页")
            import re
            ok = any(re.search(rf"(?<!\d){target}(?!\d)", value) for value in ids)
            return ("通过" if ok else "失败"), f"已进入结果用户主页，页面展示号码 {', '.join(ids)}，搜索 ID 为 {target}"
        self.step("进入搜索用户主页", f"用户主页 ID 与 {target} 一致", profile)

    def search_result(self, nodes):
        return next((node for node in with_id(nodes, "tv_user_uid") if exact_uid(node, SEARCH_ID)), None)

    def search_user(self):
        self.press_id("searchIV")
        self.press_id("edit_keyword")
        self.input_text(SEARCH_ID)
        self.press_id("btn_search")
        self.phone.wait("精确匹配的用户搜索结果", self.search_result)
        return f"搜索结果显示用户 ID {SEARCH_ID}"

    def open_search_result(self):
        self.phone.tap(self.phone.wait("精确匹配的用户搜索结果", self.search_result))
        self.phone.wait("用户主页显示相同的 ID", lambda nodes: exact_uid(find(nodes, "tv_uid"), SEARCH_ID))
        require(self.activity_is(".main.my.UserDetailActivity"), "未进入个人主页")
        # The next scenario restores the main UI using bounded back navigation.
        return f"用户主页显示 ID {SEARCH_ID}"

    def return_to_main(self):
        for _ in range(4):
            nodes = self.phone.nodes()
            if find(nodes, "tab_find") is not None and self.activity_is(".main.MainActivity"):
                return
            self.phone.back()
        require(self.activity_is(".main.MainActivity"), "未能返回应用主界面")

    def dynamic(self):
        def open_feed():
            self.return_to_main()
            self.tab("tab_dynamic", "rv_dynamics")
            self.top_tab("最新")

        self.step("进入动态列表", "底部第 2 个标签选中", open_feed)
        self.step("点赞一条用户动态", "点赞状态选中且计数增加 1，或保留已点赞状态", self.like_post)
        self.step("评论同一条用户动态", "新评论出现在动态详情，评论数增加", self.comment_post)
        self.step("打开动态编辑页", "文本编辑框和发布按钮可见", self.open_editor)
        self.step("输入动态文案", f"编辑框显示 {POST}", self.fill_post)
        self.step("发布并核对动态", f"动态列表显示 {POST}", self.publish_post)

    def post_card(self, nodes, initial=False):
        container = find(nodes, "rv_dynamics")
        for card in list(container) if container is not None else []:
            part = children(card)
            text = find(part, "tv_dynamic_content")
            if text is None or not visible(find(part, "v_like_click")):
                continue
            label = text.get("text")
            if (initial and label and label != POST and find(part, "tv_dynamic_like_count") is not None and find(part, "tv_dynamic_like_count").get("selected") != "true") or (not initial and label == self.post_text):
                return card
        return None

    def like_post(self):
        for _ in range(8):
            card = self.post_card(self.phone.nodes(), initial=True)
            if card is not None:
                break
            self.phone.adb("shell", "input", "swipe", "540", "1720", "540", "710", "480")
        else:
            raise Blocked("滚动列表后仍未找到可点赞的其他用户动态")
        part = children(card)
        self.post_text = find(part, "tv_dynamic_content").get("text")
        old = find(part, "tv_dynamic_like_count")
        require(count(old) is not None, "无法确认点赞数")
        if old.get("selected") == "true":
            return f"目标动态当前已点赞，计数 {count(old)}"
        self.phone.tap(find(part, "v_like_click"))

        def liked(nodes):
            updated = find(children(self.post_card(nodes)), "tv_dynamic_like_count")
            return updated is not None and updated.get("selected") == "true" and count(updated) == count(old) + 1

        self.phone.wait("目标动态已点赞且计数增加", liked)
        return f"点赞数 {count(old)} → {count(old) + 1}"

    def comment_post(self):
        part = children(self.phone.wait("同一条动态", self.post_card))
        before = count(find(part, "tv_dynamic_comment_count"))
        require(before is not None, "无法确认评论初始计数")
        self.phone.tap(find(part, "v_comment_click"))

        def editor(nodes):
            modal = find(nodes, "contentET")
            if visible(modal):
                return modal
            field = find(nodes, "inputET")
            return field if visible(field) else None

        field = self.phone.wait("评论编辑框", editor)
        if field.get("focused") != "true":
            self.phone.tap(field)
        self.input_text(COMMENT)
        self.phone.wait("评论框中的完整文案", lambda nodes: any(
            n.get("text")==COMMENT for n in nodes if n.get("class","").endswith("EditText")))
        self.press_id("sendIV")

        def commented(nodes):
            number = count(find(nodes, "tv_comment_count"))
            return number is not None and number > before and find(nodes, "tv_content", COMMENT) is not None

        self.phone.wait("评论内容和新计数", commented)
        return f"动态详情显示评论 {COMMENT}，评论数已增加"

    def open_editor(self):
        self.phone.back()
        self.wait_id("rv_dynamics")
        self.press_id("iv_dynamic_post")
        self.wait_id("edit_publish_text")
        self.wait_id("btn_publish")

    def fill_post(self):
        self.press_id("edit_publish_text")
        self.input_text(POST)
        self.wait_id("edit_publish_text", POST)

    def publish_post(self):
        self.press_id("btn_publish")
        self.wait_id("rv_dynamics")
        first = self.phone.wait("动态列表首条内容", lambda nodes: find(children(find(nodes, "rv_dynamics")), "tv_dynamic_content"))
        require(first.get("text") == POST, "返回列表后首条动态文案与发布内容不一致")
        return f"列表首条动态显示 {POST}"

    def rankings(self):
        self.step("进入语音房列表", "底部第 3 个标签选中，推荐页可见", self.open_room_list)
        self.step("下拉刷新房间列表", "两个榜单入口可见", self.refresh_rankings)
        self.step("打开 Top 房间", "房间榜单的小时榜与日榜可见", self.open_room_rank)
        self.step("切换房间小时榜", "小时榜内容区域可见", self.open_hour_rank)
        self.step("退出 Top 房间", "返回语音房列表", self.close_room_rank)
        self.step("打开并查看 Top 友谊榜", "友情榜 H5 内容呈现", self.open_friend_rank)
        self.step("退出 Top 友谊榜", "返回语音房列表", self.close_friend_rank)
        for label in ("关注", "推荐", "交友"):
            self.step(f"切换并下拉刷新「{label}」", "顶部标签已切换，下拉后页面可用",
                      lambda label=label: self.refresh_top_tab(label))
        self.step("切回语音房推荐页", "推荐页的榜单入口重新显示", self.back_to_recommended)

    def refresh_rankings(self):
        self.pull_down()
        self.wait_id("heat_ranking")
        self.wait_id("friendship_ranking")

    def open_room_rank(self):
        self.press_id("heat_ranking")
        self.wait_id("hoursRankTV")
        self.wait_id("daysRankTV")
        empty = find(self.phone.nodes(), "empty_text")
        return f"小时榜与日榜可见，当前显示「{empty.get('text')}」" if empty is not None else "小时榜与日榜可见"

    def open_hour_rank(self):
        self.press_id("hoursRankTV")
        self.wait_id("contentFL")

    def close_room_rank(self):
        self.press_id("closeIV")
        self.wait_id("party_container")

    def screen(self):
        with Image.open(BytesIO(self.phone.adb("exec-out", "screencap", "-p"))) as image:
            return image.convert("RGB")

    def open_friend_rank(self):
        self.press_id("friendship_ranking")
        self.wait_id("h5_container")
        require(self.activity_is(".h5.BizH5Activity"), "未进入榜单 H5 页面")

        def ranking_visible(_):
            pixels = list(self.screen().resize((36, 80)).crop((1, 6, 35, 57)).getdata())
            colourful = sum(blue > green + 48 and red > 95 for red, green, blue in pixels)
            return colourful > len(pixels) * .55

        try:
            self.phone.wait("截图中出现友情榜版面", ranking_visible, seconds=15)
        except UiError:
            return "待复核", "已进入榜单 H5。请在截图中核对友情榜内容是否完整"
        return "H5 已显示与真机友情榜截图相符的紫粉色版面，榜单细节可从截图查看"

    def close_friend_rank(self):
        self.phone.tap_xy(54, 196)
        self.wait_id("party_container")

    def refresh_top_tab(self, label):
        self.top_tab(label)
        return self.pull_down()

    def back_to_recommended(self):
        self.top_tab("推荐")
        self.wait_id("heat_ranking")

    def direct_chat(self):
        def open_messages():
            self.return_to_main()
            self.tab("tab_message", "message_tabs_container")

        self.step("进入消息列表", "底部第 4 个标签选中", open_messages)
        self.step("进入指定会话", "会话顶部资料卡对应测试用户", self.open_chat)
        self.step("发送文字", "发送方会话新增文字气泡", self.send_direct_text)
        self.step("发送内置表情", "发送方会话出现新增表情", self.send_direct_emoji)
        self.step("本地相册选择第 9 张图片并发送", "按相册显示顺序选中第 9 张图片，发送方会话出现对应图片", self.send_picture)
        self.step("查看聊天基础信息卡", "昵称和右侧主页入口可见", self.chat_card)
        self.step("进入对方个人主页", "主页昵称与会话一致", self.open_chat_profile)

    def open_chat(self):
        for _ in range(4):
            candidate = find(self.phone.nodes(), "tv_conversation_nickname", self.args.chat_user)
            if visible(candidate):
                self.phone.tap(candidate)
                break
            self.phone.adb("shell", "input", "swipe", "515", "1610", "515", "570", "500")
        else:
            raise Blocked(f"消息列表中未找到指定测试会话 {self.args.chat_user}")
        self.wait_id("edit_text_input")
        self.chat_card()
        return f"已打开会话 {self.args.chat_user}"

    def observations(self, identifier, label=None):
        return [node for node in with_id(self.phone.nodes(), identifier)
                if visible(node) and (label is None or node.get("text") == label)]

    def send_direct_text(self):
        message = f"Hello! Kachi chat test {datetime.now():%H:%M:%S}."
        before = len(self.observations("tv_chat_content", message))
        self.press_id("edit_text_input")
        self.input_text(message)
        sent_minute = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%H:%M")
        self.press_id("btn_text_send")

        def outgoing(nodes):
            bubbles = [n for n in with_id(nodes, "tv_chat_content") if visible(n)]
            matches = [n for n in bubbles if n.get("text") == message]
            if len(matches) > before:
                return True
            stamps = with_id(nodes, "tv_chat_time")
            field = find(nodes, "edit_text_input")
            return bool(matches and bubbles[-1] is matches[-1] and stamps
                        and stamps[-1].get("text") == sent_minute
                        and field is not None and field.get("text") != message)

        self.phone.wait("新的发送方文字气泡", outgoing)
        return f"新发文字显示在会话内 · {message}"

    def choose_emoji(self):
        self.wait_id("tv_name", "开心心")
        self.press_id("tv_name", "开心心")

    def send_direct_emoji(self):
        before_nodes = self.phone.nodes()
        before = len(with_id(before_nodes, "emojiIV"))
        last = bounds(with_id(before_nodes, "emojiIV")[-1]) if before else None
        self.press_id("img_input_emoji")
        self.choose_emoji()

        def new_emoji(nodes):
            emojis = [node for node in with_id(nodes, "emojiIV") if visible(node)]
            return bool(emojis) and (not before or len(emojis) > before or bounds(emojis[-1]) != last)

        self.phone.wait("会话中出现已发送表情", new_emoji)
        return "发送方会话新增内置表情「开心心」"

    def allow_media_prompt(self, nodes):
        dialog = next((node for node in nodes if node.get("resource-id", "").endswith("/permission_message")), None)
        if dialog is None or "Kachi" not in dialog.get("text", ""):
            return False
        text = dialog.get("text", "")
        if "麦克风" in text or "摄像头" in text:
            suffix = "/permission_allow_one_time_button"
        elif "存储空间" in text or "照片" in text:
            suffix = "/permission_allow_button"
        else:
            return False
        button = next((node for node in nodes if node.get("resource-id", "").endswith(suffix)), None)
        require(visible(button), f"无法处理权限弹窗 · {text}")
        self.phone.tap(button)
        return True

    def send_picture(self):
        from PIL import ImageChops, ImageOps, ImageStat

        self.press_id("photoIV")
        def photos(nodes):
            if self.allow_media_prompt(nodes):
                return None
            grid = find(nodes, "rvList")
            if grid is None:
                return None
            cells = []
            for item in list(grid):
                part = children(item)
                box = find(part, "layout_check")
                if visible(box) and not any(re.search(r"\d+:\d{2}", n.get("text", "")) for n in part):
                    cells.append((item, box))
            return cells or None

        cells = self.phone.wait("本地相册可选图片", photos)
        # Use an existing gallery image. No file is created or copied to the phone.
        cells.sort(key=lambda cell: (bounds(cell[0])[1], bounds(cell[0])[0]))
        if len(cells)<9:
            raise Blocked(f"相册首屏识别到 {len(cells)} 张图片，需继续核实第 9 张的位置")
        item, checkbox = cells[8]
        picture = self.screen().crop(bounds(item))
        self.phone.tap(checkbox)
        button = self.phone.wait("相册选中一张图片", lambda nodes: next((
            n for n in with_id(nodes, "tvConfirm") if re.search(r"[（(]1[）)]", n.get("text", ""))), None))
        frame = self.screen()
        # Keep the selection and the confirmation control; mask unrelated thumbnails.
        grid = find(self.phone.nodes(), "rvList")
        if grid is not None:
            box = bounds(item)
            selected = frame.crop(box)
            ImageDraw.Draw(frame).rectangle(bounds(grid), fill="#303134")
            frame.paste(selected, box[:2])
            draw = ImageDraw.Draw(frame)
            for index,(thumb,_) in enumerate(cells[:9],1):
                x,y,_,_=bounds(thumb)
                draw.rectangle((x+8,y+8,x+42,y+38),fill="#173c45")
                draw.text((x+16,y+14),str(index),fill="white")
        name = f"{self.step_number:02d}-相册第9张已选中.png"
        frame.save(self.output / name)
        self.extra.append(name)
        self.phone.tap(button)
        self.wait_id("rv_chat_list")
        def same_picture(nodes):
            frame = self.screen()
            for n in children(find(nodes, "rv_chat_list")):
                if not visible(n) or not n.get("class","").endswith("ImageView"):
                    continue
                l,t,r,b=bounds(n)
                if l<frame.width*.47 or r-l<150 or b-t<120:
                    continue
                target=frame.crop((l,t,r,b))
                a=ImageOps.fit(picture,(28,28)).crop((6,6,22,22))
                b=ImageOps.fit(target,(28,28)).crop((6,6,22,22))
                if max(ImageStat.Stat(ImageChops.difference(a,b)).mean)<20:
                    return True
            return False
        try:
            self.phone.wait("本机发送的图片气泡与相册缩略图一致",same_picture,seconds=12)
        except UiError:
            return "待复核","本地相册已选中并提交第 9 张图片，需对照选图与本次会话截图确认"
        return "从手机本地相册按显示顺序选中第 9 张图片并发送，发送方图片气泡与缩略图一致"

    def chat_card(self):
        for _ in range(7):
            if visible(find(self.phone.nodes(), "nickNameTV", self.args.chat_user)):
                break
            self.phone.swipe_down(548, 490, 1680)
        self.wait_id("nickNameTV", self.args.chat_user)
        self.wait_id("iv_right_arrow")

    def open_chat_profile(self):
        self.press_id("iv_right_arrow")
        self.phone.wait("对应聊天用户的个人主页", lambda nodes: any(
            node.get("text", "").endswith(self.args.chat_user) for node in with_id(nodes, "tv_my_nickname")
        ))
        require(self.activity_is(".main.my.UserDetailActivity"), "未进入对方个人主页")

    def open_room_list(self):
        self.return_to_main()
        self.switch_to_rooms()
        self.top_tab("推荐")

    def voice_room(self):
        self.step("进入语音房列表", "语音房推荐列表已显示", self.open_room_list)
        self.step("下拉刷新语音房", "刷新后的房间卡片可见", lambda: self.pull_down(require_rooms=True))
        self.step("进入刷新后第一间房", "房间麦位已加载", self.enter_first_room)
        self.step("选择空位上麦", "目标麦位出现本机头像", self.move_seat)
        self.step("打开礼物面板并全选", "全部可选麦位收礼人已勾选", self.open_gifts_and_select_all)
        self.finish_gifts_and_leave()

    def finish_gifts_and_leave(self):
        self.step("选中测试礼物", f"选中单价 {self.gift_price} 金币的测试礼物", self.pick_test_gift)
        def gift_step(label, quantity):
            try:
                self.step(label, f"实际扣款等于人数 × {quantity} × {self.gift_price} 金币", lambda: self.send_verified_gift(quantity))
            except Blocked as exc:
                if "已点击一次赠送" not in str(exc):
                    raise
                # Preserve the failed receipt. The following separately requested send uses a fresh balance.
                self.gift_balance = None

        gift_step("向全部收礼人送 1 份", 1)
        self.step("切换批量 10 份", "数量显示 x10", self.ensure_ten)
        for number in range(1, 4):
            gift_step(f"批量送礼第 {number} 次", 10)
        self.finish_room_actions()

    def finish_room_actions(self):
        self.step("关闭礼物面板", "回到麦位与公屏界面", self.close_gifts)
        self.step("换到另一空麦位", "新麦位出现头像且原位腾空", self.move_seat)
        self.step("公屏发送内置表情", "房间公屏新增「开心心」", self.send_room_emoji)
        self.step("公屏发送文字", f"公屏显示 {ROOM_TEXT}", self.send_room_text)

        def confirm_dialog():
            self.open_leave_menu()
            return self.choose_leave()

        self.step("打开退房确认", "退房确认对话框可见", confirm_dialog)
        self.step("确认退出并回房间列表", "底部语音房标签仍选中", self.leave_and_verify)

    def enter_first_room(self):
        room = self.phone.wait("刷新后第一间房", self.room_card)
        self.phone.tap(room)

        def entered(nodes):
            if self.allow_media_prompt(nodes) or self.dismiss_room_popup(nodes):
                return None
            return find(nodes, "seat_container")

        self.phone.wait("房间麦位", entered)
        require(self.activity_is(".room.RoomActivity"), "未进入语音房")
        identity = self.wait_id("tv_room_outid")
        return f"已进入语音房 {identity.get('text', '')}"

    def seat_nodes(self, nodes):
        seats = {}
        for node in reversed(children(find(nodes, "seat_container"))):
            contents = children(node)
            numbers = with_id(contents, "tv_seat_number")
            if len(numbers) != 1:
                continue
            if find(contents, "iv_empty_seat") is not None or find(contents, "img_anchor_avatar") is not None:
                seats.setdefault(numbers[0].get("text", ""), node)
        return [seats[key] for key in sorted(seats, key=lambda value: int(value) if value.isdigit() else 999)]

    def seat_node(self, nodes, number):
        return next((node for node in self.seat_nodes(nodes)
                     if find(children(node), "tv_seat_number", number) is not None), None)

    def move_seat(self):
        def empty_seat(nodes):
            for container in self.seat_nodes(nodes):
                seat = find(children(container), "iv_empty_seat")
                if visible(seat):
                    return container
            return None

        selected = self.phone.wait("可用的空麦位", empty_seat)
        new_number = find(children(selected), "tv_seat_number").get("text")
        previous = self.active_seat
        require(previous != new_number, "所选空麦与已记录的当前麦位相同")
        self.phone.tap(find(children(selected), "iv_empty_seat"))

        def confirmed(nodes):
            if self.allow_media_prompt(nodes):
                return False
            occupied = find(children(self.seat_node(nodes, new_number)), "img_anchor_avatar") is not None
            vacated = previous is None or find(children(self.seat_node(nodes, previous)), "iv_empty_seat") is not None
            return occupied and vacated

        self.phone.wait("新麦位出现头像且原麦位腾空", confirmed)
        self.active_seat = new_number
        return f"已上 {new_number} 号麦" if previous is None else f"{previous} 号麦 → {new_number} 号麦，原麦位已腾空"

    def open_gifts_and_select_all(self):
        self.open_gifts()
        checkbox = self.wait_id("iv_select_all")
        if checkbox.get("selected") != "true":
            self.press_id("v_select_all")
        self.phone.wait("所有可选麦位收礼人已全选", self.all_selected)

    def first_gift(self, nodes):
        cards = with_id(children(find(nodes, "rv_gifts")), "cl_gift_item")
        for card in cards:
            part = children(card)
            send = find(part, "tv_gift_send")
            if visible(send) and bounds(card)[:2] == self.gift_anchor and coins(find(part, "tv_gift_star")) == self.gift_price:
                return card
        return None

    def pick_test_gift(self):
        for _ in range(8):
            nodes = self.phone.nodes()
            options = []
            for card in with_id(children(find(nodes, "rv_gifts")), "cl_gift_item"):
                part = children(card)
                name = find(part, "tv_gift_name")
                if visible(name) and coins(find(part, "tv_gift_star")) == self.gift_price:
                    options.append((card, name))
            if options:
                card, name = next(((card, name) for card, name in options
                                   if name.get("text") == "Krathong"), options[0])
                bottom_bar = find(nodes,"gift_bottom_action")
                if visible(bottom_bar) and bounds(card)[3] > bounds(bottom_bar)[1]:
                    self.phone.adb("shell","input","swipe","540","1890","540","1640","550")
                    continue
                self.gift_anchor = bounds(card)[:2]
                self.phone.tap(name)
                self.phone.wait(f"{self.gift_price} 金币礼物已选中", self.first_gift)
                return f"已选中「{name.get('text')}」，单价 {self.gift_price} 金币"
            self.phone.adb("shell", "input", "swipe", "540", "1950", "540", "1515", "520")
        raise Blocked(f"没有找到可见的 {self.gift_price} 金币礼物")

    def ensure_ten(self):
        if find(self.phone.nodes(), "tv_select_gift_num", "x10") is None:
            self.open_quantity()
            self.choose_ten()
        return "礼物数量为 x10"

    def send_verified_gift(self, quantity):
        if quantity == 10:
            self.ensure_ten()
        nodes = self.phone.nodes()
        before = coins(find(nodes, "tv_balance"))
        require(before is not None, "无法读取面板钱包余额")
        if self.gift_balance is not None:
            require(before == self.gift_balance, "当前余额与上一笔送礼后记录的余额不同")
        if not self.all_selected(nodes):
            raise Blocked("当前收礼人全选状态已变化，停止赠送")
        result = self.send_gift(quantity, everyone=True)
        people = COMMON["selected_recipient_count"](nodes)
        self.gift_balance = before - quantity * people * self.gift_price
        return result

    def send_room_emoji(self):
        self.phone.tap_xy(305, 2238)
        self.choose_emoji()

        def has_emoji(nodes):
            handles = [node for node in with_id(nodes, "tv_chat_nickname") if visible(node)]
            if not handles:
                return False
            top = bounds(handles[-1])[3]
            if top >= 2160:
                return False
            frame = self.screen().crop((150, top, 310, min(top + 155, 2160)))
            pixels = list(frame.getdata())
            white = sum(r > 230 and g > 230 and b > 220 for r, g, b in pixels)
            yellow = sum(r > 230 and g > 174 and b < 100 for r, g, b in pixels)
            return white > 300 and yellow > 75

        try:
            self.phone.wait("公屏最后一条消息出现白黄兔子表情", has_emoji, seconds=12)
        except UiError:
            return "待复核", "已发送「开心心」。请从本步截图核对房间公屏的表情结果"
        return "公屏最后一条消息处已显示与「开心心」表情相符的白黄图案"

    def send_room_text(self):
        self.phone.tap_xy(150, 2230)
        self.wait_id("edit_comment")
        self.input_text(ROOM_TEXT)
        self.press_id("btn_send")
        self.wait_id("chat_comment", ROOM_TEXT)
        return f"房间公屏显示 {ROOM_TEXT}"

    def leave_and_verify(self):
        self.confirm_leave()
        self.phone.wait("底部语音房仍选中", lambda nodes: any(
            node.get("selected") == "true" for node in with_id(nodes, "tab_party")))
        return "已退出房间并返回语音房推荐列表"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True, help="ADB 真机序列号")
    parser.add_argument("--port", default=5037, type=int, help="ADB 服务端口")
    parser.add_argument("--already-logged-in", action="store_true", help="从当前已登录的测试会话开始")
    parser.add_argument("--scenario", nargs="+", type=int, choices=NAMES, default=list(NAMES),
                        help="默认按顺序运行场景 1–5，可指定子集")
    parser.add_argument("--gift-price", type=int, default=10, help="礼物单价（金币）")
    parser.add_argument("--chat-user", default="GH8580", help="场景四中现有测试会话的准确昵称")
    parser.add_argument("--output", type=Path, help="本次执行新建的报告目录")
    args = parser.parse_args()
    stamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d-%H%M%S-%f")
    root = (args.output or HERE / "runs" / f"replay-{stamp}").resolve()
    try:
        root.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        parser.error(f"报告目录无法创建：{exc}")
    version_info = Device(args.device, args.port).adb("shell", "dumpsys", "package", "chat.bithouse.kachi").decode()
    version = re.search(r"versionName=([^\s]+)", version_info)
    (root / "run.json").write_text(json.dumps({"version": version.group(1) if version else "未知","port":args.port}))
    print(f"报告 {root / '测试汇总.html'}", flush=True)
    return Suite(PopupDevice(args.device, args.port), root, args).run_all(list(dict.fromkeys(args.scenario)))


if __name__ == "__main__":
    sys.exit(main())
