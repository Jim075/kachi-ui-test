#!/usr/bin/env python3
"""Replay the Kachi 5.0.1 dev Android room flow observed on the OPPO test phone."""

import argparse
from pathlib import Path
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PACKAGE = "chat.bithouse.kachi"
PREFIX = f"{PACKAGE}:id/"
GOOGLE_ACCOUNT = "com.google.android.gms:id/account_name"
GIFT_NAME = "测试123"
GIFT_PRICE = 1

# On the tested 1080 × 2400 screen, these room toolbar icons are absent from
# the accessibility hierarchy. Both coordinates were verified on the phone.
GIFT_ICON = (982, 2228)
MIC_ICON = (559, 2236)
SEAT_AVATAR_X = {1: 60, 2: 233, 3: 406}


class UiError(Exception):
    pass


def find(nodes, name, text=None):
    return next(
        (node for node in nodes
         if node.get("resource-id") == PREFIX + name
         and (text is None or node.get("text") == text)),
        None,
    )


def children(node):
    return list(node.iter("node")) if node is not None else []


def bounds(node):
    return tuple(map(int, re.findall(r"\d+", node.get("bounds", ""))))


def seat(nodes, number, occupied):
    identifier = "img_anchor_avatar" if occupied else "iv_empty_seat"
    return next(
        (node for node in children(find(nodes, "seat_container"))
         if node.get("resource-id") == PREFIX + identifier
         and bounds(node)[:2] == (SEAT_AVATAR_X[number], 403)),
        None,
    )


def gift_card(nodes):
    for node in nodes:
        if node.get("resource-id") == PREFIX + "cl_gift_item":
            row = children(node)
            if find(row, "tv_gift_name", GIFT_NAME) is not None:
                return node
    return None


def selected_recipient_count(nodes):
    return sum(
        node.get("resource-id") == PREFIX + "v_anchor_selected"
        and node.get("selected") == "true"
        for node in children(find(nodes, "anchor_list"))
    )


def coins(node):
    if node is None:
        return None
    value = node.get("text", "").strip()
    if value.isdecimal():
        return int(value)
    if re.fullmatch(r"[0-9]{1,3}([.,])[0-9]{3}(?:\1[0-9]{3})*", value):
        return int(value.replace(",", "").replace(".", ""))
    return None


class Device:
    def __init__(self, serial, port, evidence_dir=None):
        self.command = ["adb", "-P", str(port), "-s", serial]
        self.dump_path = "/data/local/tmp/kachi-room-flow.xml"
        self.evidence_dir = evidence_dir

    def capture(self, name):
        if self.evidence_dir is not None:
            (self.evidence_dir / name).write_bytes(self.adb("exec-out", "screencap", "-p"))

    def adb(self, *args):
        return subprocess.check_output([*self.command, *args], timeout=18)

    def nodes(self):
        try:
            self.adb("shell", "uiautomator", "dump", self.dump_path)
            xml = self.adb("exec-out", "cat", self.dump_path)
            return list(ET.fromstring(xml).iter("node"))
        finally:
            self.adb("shell", "rm", "-f", self.dump_path)

    def wait(self, label, probe, seconds=30):
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            try:
                result = probe(self.nodes())
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ET.ParseError):
                result = None
            if result is not None and result is not False:
                return result
            time.sleep(0.5)
        raise UiError(f"等待超时：{label}")

    def tap(self, node):
        x1, y1, x2, y2 = bounds(node)
        if x2 <= x1 or y2 <= y1:
            raise UiError("控件没有可点击的屏幕区域")
        self.tap_xy((x1 + x2) // 2, (y1 + y2) // 2)

    def tap_xy(self, x, y):
        self.adb("shell", "input", "tap", str(x), str(y))

    def swipe_down(self, x, start_y, end_y):
        self.adb("shell", "input", "swipe", str(x), str(start_y), str(x), str(end_y), "565")

    def back(self):
        self.adb("shell", "input", "keyevent", "KEYCODE_BACK")


def login_to_home(device, account_row):
    nodes = device.wait("Kachi 当前页面", lambda view: view)
    google = next(
        (node for node in nodes
         if node.get("package") == PACKAGE and node.get("text") == "用 Google登录"),
        None,
    )
    if google is not None:
        device.capture("01-login.png")
        device.tap(google)

        def chooser(view):
            if not any(node.get("text") == "以继续使用Kachi" for node in view):
                return None
            return [node for node in view if node.get("resource-id") == GOOGLE_ACCOUNT] or None

        accounts = device.wait("Google 账号选择器；如需密码或验证，请在手机上处理", chooser)
        if len(accounts) < account_row:
            raise UiError(f"Google 账号选择器没有第 {account_row} 行")
        device.tap(accounts[account_row - 1])
        print(f"已选择 Google 账号第 {account_row} 行")

    def home_or_check_in(view):
        if find(view, "sevenDaySignBg") is not None:
            return find(view, "iv_close")
        return find(view, "tab_find")

    entry = device.wait("Kachi 首页或七日签到弹窗", home_or_check_in)
    if entry.get("resource-id") == PREFIX + "iv_close":
        device.tap(entry)
        entry = device.wait("Kachi 首页底部导航", lambda view: find(view, "tab_find"))
    device.tap(entry)
    device.wait("首页下拉刷新区", lambda view: find(view, "sub_tab_pullrefresh"))
    device.capture("02-home.png")
    print("已进入首页")


def enter_room(device, already_on_room_list=False):
    if not already_on_room_list:
        device.swipe_down(540, 420, 1450)
        time.sleep(2)
        device.tap(device.wait("语音房底部标签", lambda view: find(view, "tab_party")))
    device.wait("语音房列表", lambda view: find(view, "party_container"))

    def first_room(nodes):
        for node in children(find(nodes, "rv_tab_items")):
            if node.get("resource-id") == PREFIX + "card_content":
                if find(children(node), "party_name") is not None:
                    return node
        return None

    for attempt in range(1, 4):
        device.swipe_down(545, 925, 1775)
        time.sleep(3)
        try:
            room = device.wait("刷新后的可见房间卡片", first_room, seconds=10)
            break
        except UiError:
            if attempt == 3:
                raise
            print(f"第 {attempt} 次刷新后列表为空，重新刷新")
    device.capture("03-refreshed-room-list.png")
    print("已刷新首页和语音房列表，找到房间卡片")
    device.tap(room)

    def ready(nodes):
        if find(nodes, "titleTV", "任务完成") is not None:
            return find(nodes, "closeIV")
        return seat(nodes, 1, occupied=True)

    entry = device.wait("进房弹窗或有头像的 1 号麦", ready)
    if entry.get("resource-id") == PREFIX + "closeIV":
        device.tap(entry)
    device.wait("1 号麦出现用户头像", lambda view: seat(view, 1, occupied=True))
    device.capture("04-room-occupied-seat.png")
    print("已进入刷新的房间，1 号麦有用户头像")


def send_gift(device):
    nodes = device.nodes()
    occupants = [
        node for node in children(find(nodes, "seat_container"))
        if node.get("resource-id") == PREFIX + "img_anchor_avatar"
    ]
    if len(occupants) != 1 or seat(nodes, 1, occupied=True) is None:
        raise UiError("此链路要求 1 号麦是房间里唯一有头像的麦位")
    device.tap_xy(*GIFT_ICON)
    device.wait("礼物面板", lambda view: find(view, "room_gift_panel"))
    device.adb("shell", "input", "swipe", "488", "2075", "488", "1580", "550")
    item = device.wait(f"礼物 {GIFT_NAME}", gift_card)
    if coins(find(children(item), "tv_gift_star")) != GIFT_PRICE:
        raise UiError(f"{GIFT_NAME} 的价格已变化，停止赠送")
    device.tap(item)

    def ready_to_send(nodes):
        if selected_recipient_count(nodes) != 1:
            return None
        if find(nodes, "tv_select_gift_num", "x1") is None:
            return None
        balance = coins(find(nodes, "tv_balance"))
        for node in nodes:
            if node.get("resource-id") != PREFIX + "cl_gift_item":
                continue
            row = children(node)
            send = find(row, "tv_gift_send", "赠送")
            if send is not None and bounds(send)[3] > bounds(send)[1]:
                if coins(find(row, "tv_gift_star")) != GIFT_PRICE or balance is None or balance < GIFT_PRICE:
                    raise UiError("礼物价格或余额不满足送出一份的条件")
                return send, balance
        return None

    button, original_balance = device.wait("确认单一收礼人、1 金币和数量 x1", ready_to_send)
    device.capture("05-one-coin-gift.png")
    print(f"确认送礼前余额 {original_balance}，即将点击一次赠送")
    device.tap(button)  # Only one send tap. A missing confirmation is not retried.
    print("已点击一次赠送")

    def receipt(nodes):
        task = find(nodes, "contentTV")
        if task is not None and task.get("text") in {"Kirim 1 hadiah", "赠送1份礼物", "赠送 1 份礼物"}:
            return "任务完成", find(nodes, "closeIV")
        if coins(find(nodes, "tv_balance")) == original_balance - GIFT_PRICE:
            return "余额扣减 1 金币", None
        return None

    result, close = device.wait("送礼结果；超时后核对账单再决定是否重试", receipt)
    device.capture("06-gift-result.png")
    if close is not None:
        device.tap(close)
    print(f"已送出 1 份 {GIFT_NAME}，结果：{result}")

    nodes = device.wait("礼物面板或房间界面", lambda view: view)
    if find(nodes, "room_gift_panel") is not None:
        device.back()
    device.wait("礼物面板关闭", lambda view: find(view, "seat_container"))
    print("礼物面板已关闭")


def switch_mute_and_leave(device, mute_screenshot):
    for number in (2, 3):
        device.tap(device.wait(f"空闲 {number} 号麦", lambda view: seat(view, number, occupied=False)))
        device.wait(f"账号上 {number} 号麦", lambda view: seat(view, number, occupied=True))
        device.capture(f"07-seat-{number}.png")
        print(f"已确认 {number} 号麦出现头像")
    device.wait("2 号麦已腾空", lambda view: seat(view, 2, occupied=False))
    print("已上 2 号麦并换到 3 号麦")

    # The mute icon has no accessible state. Capture the post-tap UI before
    # leaving so a reviewer can confirm the slashed icon or toast.
    device.tap_xy(*MIC_ICON)
    time.sleep(0.6)
    mute_screenshot.write_bytes(device.adb("exec-out", "screencap", "-p"))
    print(f"已点击麦克风，静音状态截图：{mute_screenshot}")

    device.back()
    device.tap(device.wait("退出房间菜单", lambda view: find(view, "tv_close", "退出房间")))
    leave = device.wait(
        "退房确认或房间列表",
        lambda view: find(view, "btn_sure", "确定")
        if find(view, "tv_content", "你正在麦上聊天，是否离开当前房间") is not None
        else find(view, "party_container"),
    )
    if leave.get("resource-id") == PREFIX + "btn_sure":
        device.tap(leave)
    device.wait("语音房列表已恢复", lambda view: find(view, "party_container"))
    device.capture("09-back-to-room-list.png")
    print("已退出房间，回到语音房列表")


def main():
    parser = argparse.ArgumentParser(
        description="重放 Kachi 语音房流程。会消耗 1 金币送出一份真实礼物。"
    )
    parser.add_argument("--device", required=True, help="ADB 设备序列号")
    parser.add_argument("--port", type=int, default=5039, help="本机 ADB 服务端口")
    parser.add_argument("--account-row", type=int, choices=(1, 2), default=2,
                        help="登录页 Google 账号行号；已登录时使用现有会话")
    parser.add_argument("--mute-screenshot", type=Path, required=True,
                        help="用于人工核对静音图标的 PNG 输出路径")
    parser.add_argument("--evidence-dir", type=Path, help="保存各操作检查点的截图")
    parser.add_argument("--resume-from-room-list", action="store_true",
                        help="只在登录已验证且送礼尚未开始时，从语音房列表继续")
    args = parser.parse_args()
    device = Device(args.device, args.port, args.evidence_dir)
    try:
        available = device.adb("get-state").strip() == b"device"
        if not available or device.adb("shell", "wm", "size").decode().strip().split()[-1] != "1080x2400":
            raise UiError("需要已授权且有效分辨率为 1080x2400 的测试手机")
        args.mute_screenshot.parent.mkdir(parents=True, exist_ok=True)
        if args.evidence_dir is not None:
            args.evidence_dir.mkdir(parents=True, exist_ok=True)
        if not args.resume_from_room_list:
            login_to_home(device, args.account_row)
        enter_room(device, already_on_room_list=args.resume_from_room_list)
        send_gift(device)
        switch_mute_and_leave(device, args.mute_screenshot)
    except (UiError, OSError, subprocess.SubprocessError) as error:
        print(f"流程停止：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
