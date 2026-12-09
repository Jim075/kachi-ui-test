#!/usr/bin/env python3
"""Kachi Dev 真机回归：第二个 Google 账号 → 语音房 → 送礼与换麦 → 退出登录。"""

import argparse
from datetime import datetime
from html import escape
from io import BytesIO
from pathlib import Path
import re
import runpy
import sys
import time

from PIL import Image, ImageDraw

FLOW = runpy.run_path(str(Path(__file__).with_name("room-flow.py")))
Device, UiError, find, children, bounds, coins, selected_recipient_count = (
    FLOW[name] for name in ("Device", "UiError", "find", "children", "bounds",
                            "coins", "selected_recipient_count")
)
PACKAGE = FLOW["PACKAGE"]
PREFIX = FLOW["PREFIX"]
GOOGLE_LOGIN = "用 Google登录"
CHOOSER_TITLE = "以继续使用Kachi"
LOGOUT_PROMPT = "是否确认退出登录"
SCREEN_SIZE = (1080, 2400)


def require(condition, message):
    if not condition:
        raise UiError(message)


def exact_text(nodes, label):
    return next((node for node in nodes if node.get("text", "").strip() == label), None)


def with_id(nodes, identifier):
    return [node for node in nodes if node.get("resource-id") == PREFIX + identifier]


class RoomFlow:
    def __init__(self, phone, output):
        self.phone = phone
        self.output = output
        self.rows = []
        self.active_seat = None

    def screenshot(self, name, *, login=False):
        # Login evidence keeps the chooser header while covering the account rows.
        # Unknown Google screens get a fully masked screenshot.
        mask_from_y = None
        if login:
            mask_from_y = 0
            try:
                nodes = self.phone.nodes()
                title = exact_text(nodes, CHOOSER_TITLE)
                if title is not None and len(bounds(title)) == 4:
                    mask_from_y = bounds(title)[3]
                elif self.on_home_or_sign_in(nodes) and self.activity_is(".main.MainActivity"):
                    mask_from_y = None
            except Exception:
                pass
        data = self.phone.adb("exec-out", "screencap", "-p")
        with Image.open(BytesIO(data)) as image:
            if mask_from_y is None:
                image.verify()
                (self.output / name).write_bytes(data)
            else:
                frame = image.convert("RGB")
                ImageDraw.Draw(frame).rectangle((0, mask_from_y, frame.width, frame.height), fill="#303134")
                frame.save(self.output / name)
        return name

    def write_report(self):
        rows = []
        for number, label, status, detail, files in self.rows:
            links = " · ".join(f'<a href="{escape(name)}">{escape(name)}</a>' for name in files)
            rows.append(f"<tr><td>{number:02d}</td><td>{escape(label)}</td><td>{escape(status)}</td>"
                        f"<td>{escape(detail)}</td><td>{links}</td></tr>")
        (self.output / "逐步测试报告.html").write_text(
            '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<title>Kachi 语音房测试报告</title><style>'
            'body{font:16px system-ui;margin:2rem;color:#172126} th,td{padding:.55rem;border-bottom:1px solid #ccc;'
            'text-align:left;vertical-align:top}th{background:#edf2f5}td:last-child{min-width:8em}</style>'
            '<h1>Kachi 语音房测试报告</h1><table><thead><tr><th>步骤</th><th>操作</th><th>结果</th>'
            '<th>观察</th><th>截图</th></tr></thead><tbody>' + "\n".join(rows) + "</tbody></table></html>",
            encoding="utf-8",
        )

    def activity_is(self, suffix):
        activity = self.phone.adb("shell", "dumpsys", "activity", "activities").decode()
        return any(f"{PACKAGE}/{suffix}" in line or f"{PACKAGE}/{PACKAGE}{suffix}" in line
                   for line in activity.splitlines() if "ResumedActivity" in line)

    def wait_id(self, identifier, text=None):
        return self.phone.wait(text or identifier, lambda nodes: find(nodes, identifier, text))

    def press_id(self, identifier, text=None):
        self.phone.tap(self.wait_id(identifier, text))

    def google_accounts(self, nodes):
        if exact_text(nodes, CHOOSER_TITLE) is None:
            return None
        accounts = [node for node in nodes if node.get("resource-id") == FLOW["GOOGLE_ACCOUNT"]]
        return sorted(accounts, key=lambda node: bounds(node)[1]) if len(accounts) >= 2 else None

    def google_login(self):
        size = self.phone.adb("shell", "wm", "size").decode()
        dimensions = re.findall(r"(\d+)x(\d+)", size)
        require(dimensions and tuple(map(int, dimensions[-1])) == SCREEN_SIZE,
                "礼物和刷新坐标适用于竖屏 1080 × 2400")
        require(self.activity_is(".login.LoginActivity"), "请先把 Kachi 打开在登录页")
        self.phone.tap(self.phone.wait("Google 登录入口", lambda nodes: find(nodes, "btn_google")))
        self.phone.wait("Kachi 的 Google 账号选择器有至少两个账号", self.google_accounts)
        return "Google 账号选择器已显示"

    def pick_second_account(self):
        accounts = self.phone.wait("按屏幕顺序排列的第二个 Google 账号", self.google_accounts)
        self.phone.tap(accounts[1])
        self.phone.wait("首页或七日签到弹窗", self.on_home_or_sign_in)
        require(self.activity_is(".main.MainActivity"), "尚未进入 Kachi 主界面")
        return "已选择第二行账号并进入主界面"

    def on_home_or_sign_in(self, nodes):
        return find(nodes, "sevenDaySignBg") is not None or find(nodes, "tab_find") is not None

    def sign_in(self):
        nodes = self.phone.nodes()
        if find(nodes, "sevenDaySignBg") is None:
            return "跳过", "本次首页未弹出七日签到"
        self.screenshot("03-before.png")
        button = exact_text(nodes, "确定")
        if button is None:
            button = find(nodes, "tv_sign", "签到")
        require(button is not None, "签到弹窗中未找到可点击的主按钮")
        self.phone.tap(button)
        try:
            self.phone.wait("签到完成或签到弹窗关闭", lambda view: (
                find(view, "tv_sign", "已签到") is not None
                or (find(view, "sevenDaySignBg") is None and find(view, "tab_find") is not None)
            ), seconds=15)
        except UiError:
            self.screenshot("03-sign-in-unconfirmed.png")
            close = find(self.phone.nodes(), "iv_close")
            require(close is not None, "签到结果未确认，当前弹窗没有关闭按钮")
            self.phone.tap(close)
            self.wait_id("tab_find")
            return "失败后继续", "签到后未观察到成功状态，已保存截图并关闭弹窗"
        nodes = self.phone.nodes()
        if find(nodes, "sevenDaySignBg") is not None:
            self.press_id("iv_close")
        self.wait_id("tab_find")
        return "通过", "已处理签到弹窗并回到首页"

    def refresh_home(self):
        self.press_id("tab_find")
        self.wait_id("sub_tab_pullrefresh")
        self.phone.swipe_down(540, 420, 1450)
        time.sleep(2)
        self.wait_id("sub_tab_pullrefresh")
        return "已下拉，首页刷新区域恢复显示"

    def select_tab(self, identifier):
        self.press_id(identifier)
        self.phone.wait(f"{identifier} 选中", lambda nodes: any(
            node.get("selected") == "true" for node in with_id(nodes, identifier)))

    def switch_to_rooms(self):
        self.select_tab("tab_party")
        self.wait_id("party_container")
        return "第 3 个底部标签已选中，语音房列表已显示"

    def room_card(self, nodes):
        return next((card for card in with_id(children(find(nodes, "rv_tab_items")), "card_content")
                     if find(children(card), "party_name") is not None), None)

    def refresh_rooms(self):
        for attempt in range(1, 4):
            self.phone.swipe_down(545, 925, 1775)
            time.sleep(2)
            try:
                self.phone.wait("下拉后可见的房间卡片", self.room_card, seconds=10)
                return f"第 {attempt} 次下拉后找到可见房间卡片"
            except UiError:
                if attempt == 3:
                    raise

    def dismiss_room_popup(self, nodes):
        for marker, label, close_id in (("tv_up_title", "恭喜", "iv_close"),
                                        ("titleTV", "任务完成", "closeIV")):
            if find(nodes, marker, label) is not None:
                close = find(nodes, close_id)
                require(close is not None, f"「{label}」弹窗的关闭按钮不可见")
                self.phone.tap(close)
                return True
        return False

    def enter_room(self):
        card = self.phone.wait("刷新后列表首张房间卡片", self.room_card)
        self.phone.tap(card)
        self.phone.wait("房间界面", lambda nodes: not self.dismiss_room_popup(nodes)
                        and find(nodes, "roomRootView") is not None)
        require(self.activity_is(".room.RoomActivity"), "未进入房间 Activity")
        return "已进入下拉后列表中的第一间可见房间"

    def wait_for_avatar(self):
        avatars = self.phone.wait("任意麦位出现用户头像", lambda nodes: (
            with_id(children(find(nodes, "seat_container")), "img_anchor_avatar") or None), seconds=45)
        return f"已确认 {len(avatars)} 个麦位有用户头像"

    def open_gifts(self):
        require(self.activity_is(".room.RoomActivity"), "只有在房间内才能打开礼物面板")
        self.phone.tap_xy(*FLOW["GIFT_ICON"])
        self.wait_id("room_gift_panel")
        return "右下角礼物面板已打开"

    def first_gift(self, nodes):
        cards = with_id(children(find(nodes, "rv_gifts")), "cl_gift_item")
        return cards[0] if cards else None

    def select_first_gift(self):
        card = self.phone.wait("网格首个礼物", self.first_gift)
        if find(children(card), "tv_gift_send") is None:
            self.phone.tap(card)
        selected = self.phone.wait("首个礼物的赠送按钮", lambda nodes: (
            find(children(self.first_gift(nodes)), "tv_gift_send")))
        require(len(bounds(selected)) == 4, "首个礼物的赠送按钮没有可识别的坐标")
        return "已选中礼物网格的第一项"

    def all_selected(self, nodes):
        checkbox = find(nodes, "iv_select_all")
        targets = with_id(children(find(nodes, "anchor_list")), "v_anchor_selected")
        count = selected_recipient_count(nodes)
        return checkbox is not None and checkbox.get("selected") == "true" and 0 < count == len(targets)

    def select_all(self):
        self.select_first_gift()
        nodes = self.phone.nodes()
        checkbox = find(nodes, "iv_select_all")
        require(checkbox is not None, "面板未显示「全部」控件")
        if checkbox.get("selected") != "true":
            self.press_id("v_select_all")
        verified = self.phone.wait("全部可选麦位收礼人已勾选", lambda view: view if self.all_selected(view) else None)
        return f"全部已勾选，共 {selected_recipient_count(verified)} 位收礼人"

    def send_gift(self, quantity, *, everyone=False):
        nodes = self.phone.nodes()
        card = children(self.first_gift(nodes))
        send = find(card, "tv_gift_send")
        price = coins(find(card, "tv_gift_star"))
        before = coins(find(nodes, "tv_balance"))
        count = selected_recipient_count(nodes)
        require(send is not None, "首个礼物未被选中")
        require(find(nodes, "tv_select_gift_num", f"x{quantity}") is not None, f"数量未显示 x{quantity}")
        require(self.all_selected(nodes) if everyone else count == 1, "收礼人选择与本步预期不符")
        require(price is not None and price > 0 and before is not None, "无法读取有效的单价或余额")
        expected = quantity * count * price
        require(before >= expected, f"余额不足，预计扣减 {expected:,} 金币")
        self.screenshot("19-before.png" if everyone else "11-before.png")
        self.phone.tap(send)

        def receipt(view):
            if find(view, "room_gift_panel") is None and find(view, "seat_container") is not None:
                self.open_gifts()
                return None
            if self.dismiss_room_popup(view):
                return None
            balance = coins(find(view, "tv_balance"))
            return balance if balance is not None and balance != before else None

        try:
            after = self.phone.wait("送礼后金币余额发生变化", receipt, seconds=45)
        except UiError as exc:
            raise UiError(f"已点击一次赠送，扣款未确认。赠送前余额 {before:,}，预计扣款 {expected:,}") from exc
        require(before - after == expected,
                f"已点击一次赠送。{count} 人 × {quantity} 份 × {price} 金币，应扣 {expected:,}，面板余额 {before:,} → {after:,}，变化 {after-before:+,}，与预期不符")
        return f"{count} 位 × {quantity} 份 × {price:,} 金币，余额 {before:,} → {after:,}"

    def close_gifts(self):
        def panel_ready(nodes):
            return not self.dismiss_room_popup(nodes) and find(nodes, "room_gift_panel") is not None

        self.phone.wait("可关闭的礼物面板", panel_ready)
        self.phone.back()
        self.phone.wait("礼物面板已关闭且麦位可见", lambda nodes: (
            find(nodes, "room_gift_panel") is None and find(nodes, "seat_container") is not None))
        return "礼物面板已关闭，麦位可见"

    def move_to_empty_seat(self):
        previous = self.active_seat

        def seat_at(nodes, identifier, position):
            return next((node for node in with_id(children(find(nodes, "seat_container")), identifier)
                         if bounds(node)[:2] == position), None)

        def available_seat(nodes):
            return next((node for node in with_id(children(find(nodes, "seat_container")), "iv_empty_seat")
                         if len(bounds(node)) == 4 and bounds(node)[:2] != previous), None)

        target = self.phone.wait("可用的空麦位", available_seat)
        position = bounds(target)[:2]
        self.phone.tap(target)
        self.phone.wait("目标麦位出现头像，原麦位腾空", lambda nodes: (
            seat_at(nodes, "img_anchor_avatar", position) is not None
            and (previous is None or seat_at(nodes, "iv_empty_seat", previous) is not None)))
        self.active_seat = position
        x, y = position
        current_number = round((y - 403) / 258) * 6 + round((x - 60) / 173) + 1
        if previous is None:
            return f"{current_number} 号麦已出现头像"
        return f"已切换到 {current_number} 号麦，原麦位已腾空"

    def ten_option(self, nodes):
        options = [node for node in with_id(nodes, "tv_select_num") if node.get("text", "").strip() in {"10", "x10", "×10"}
                   and len(bounds(node)) == 4 and bounds(node)[3] > bounds(node)[1]]
        return options[0] if len(options) == 1 else None

    def open_quantity(self):
        self.wait_id("tv_select_gift_num", "x1")
        self.phone.tap_xy(930, 2280)
        self.phone.wait("唯一可见的 10 份选项", self.ten_option)
        return "数量菜单已显示 10 份选项"

    def choose_ten(self):
        self.phone.tap(self.phone.wait("10 份选项", self.ten_option))
        self.wait_id("tv_select_gift_num", "x10")
        return "数量显示 x10"

    def open_leave_menu(self):
        self.phone.back()
        self.wait_id("tv_close")
        return "房间菜单显示「退出房间」"

    def choose_leave(self):
        self.press_id("tv_close")
        self.wait_id("btn_sure")
        return "退房确认弹窗已显示"

    def confirm_leave(self):
        self.press_id("btn_sure")
        self.wait_id("party_container")
        require(self.activity_is(".main.MainActivity"), "还未退出房间界面")
        return "已回到语音房列表"

    def open_profile(self):
        self.select_tab("tab_my")
        return "第 5 个底部标签「我的」已选中"

    def scroll_to(self, label):
        for attempt in range(5):
            node = exact_text(self.phone.nodes(), label)
            if node is not None and node.get("package") == PACKAGE:
                return node
            if attempt < 4:
                self.phone.adb("shell", "input", "swipe", "540", "1900", "540", "830", "500")
        raise UiError(f"滚动后未找到「{label}」")

    def open_settings(self):
        self.phone.tap(self.scroll_to("设置"))
        self.wait_id("tv_topbar_title", "设置")
        return "已进入设置页"

    def find_logout(self):
        self.scroll_to("退出登录")
        return "设置页已显示「退出登录」"

    def logout(self):
        self.phone.tap(self.scroll_to("退出登录"))

        def outcome(nodes):
            google = exact_text(nodes, GOOGLE_LOGIN)
            if google is not None:
                return google
            if any(node.get("text", "").strip().rstrip("？?") == LOGOUT_PROMPT for node in nodes):
                return exact_text(nodes, "确定")
            return None

        view = self.phone.wait("登录页或退出登录确认弹窗", outcome)
        if view.get("text") != GOOGLE_LOGIN:
            self.screenshot("27-confirm.png")
            self.phone.tap(view)
            self.phone.wait("Google 登录入口重新显示", lambda nodes: exact_text(nodes, GOOGLE_LOGIN))
        require(self.activity_is(".login.LoginActivity"), "退出后未回到登录 Activity")
        return "已退出账号，Kachi 登录页重新显示 Google 登录入口"

    def run(self):
        steps = [
            ("打开 Google 登录", self.google_login),
            ("选择第二个账号", self.pick_second_account),
            ("确认七日签到", self.sign_in),
            ("首页下拉刷新", self.refresh_home),
            ("切换第 3 个标签", self.switch_to_rooms),
            ("刷新语音房列表", self.refresh_rooms),
            ("进入下拉后的首间房", self.enter_room),
            ("等待任意麦位出现头像", self.wait_for_avatar),
            ("打开礼物面板", self.open_gifts),
            ("选中第一个礼物", self.select_first_gift),
            ("单送一个礼物", lambda: self.send_gift(1)),
            ("关闭礼物面板", self.close_gifts),
            ("上麦", self.move_to_empty_seat),
            ("切换到另一空麦位", self.move_to_empty_seat),
            ("重新打开礼物面板", self.open_gifts),
            ("勾选全部可选收礼人", self.select_all),
            ("打开礼物数量选择器", self.open_quantity),
            ("选择每人 10 份", self.choose_ten),
            ("向全部已选麦位赠送", lambda: self.send_gift(10, everyone=True)),
            ("关闭批量送礼面板", self.close_gifts),
            ("打开退房菜单", self.open_leave_menu),
            ("点击退出房间", self.choose_leave),
            ("确认退房并返回列表", self.confirm_leave),
            ("切换第 5 个标签「我的」", self.open_profile),
            ("打开设置", self.open_settings),
            ("滚动到退出登录入口", self.find_logout),
            ("退出账号并校验登录页", self.logout),
        ]
        stopped = False
        for number, (label, action) in enumerate(steps, 1):
            files = []
            if stopped:
                status, detail = "未执行", "前置步骤失败"
            else:
                try:
                    result = action()
                    status, detail = result if isinstance(result, tuple) else ("通过", result)
                except Exception as exc:
                    status, detail = "失败", str(exc)
                    stopped = True
                try:
                    self.screenshot(f"{number:02d}.png", login=number <= 2)
                except Exception as exc:
                    status, detail = "失败", f"{detail}。截图失败：{exc}"
                    stopped = True
                files = [path.name for path in sorted(self.output.glob(f"{number:02d}*.png"))]
            self.rows.append((number, label, status, detail, files))
            self.write_report()
            print(f"{number:02d} {status} {label} | {detail}", flush=True)
        return int(any(row[2].startswith("失败") for row in self.rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True, help="adb devices -l 中的真机序列号")
    parser.add_argument("--port", type=int, default=5039, help="ADB 服务端口，默认 5039")
    parser.add_argument("--output", type=Path, help="新建报告目录，默认在脚本旁按运行时间创建")
    args = parser.parse_args()
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = args.output or Path(__file__).resolve().with_name(f"extended-{timestamp}")
    try:
        output.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        parser.error(f"无法创建报告目录 {output}：{exc}")
    print(f"报告目录 {output.resolve()}", flush=True)
    return RoomFlow(Device(args.device, args.port), output).run()


if __name__ == "__main__":
    sys.exit(main())
