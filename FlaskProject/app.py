import os
import csv
import hashlib
import random
import itertools
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, jsonify

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-me")
os.makedirs("data", exist_ok=True)

# ==================== 24 色环（每 15°） ====================
def hsv_to_rgb(h, s, v):
    i = int(h * 6.0)
    f = h * 6.0 - i
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    i = i % 6
    if i == 0: r, g, b = v, t, p
    elif i == 1: r, g, b = q, v, p
    elif i == 2: r, g, b = p, v, t
    elif i == 3: r, g, b = p, q, v
    elif i == 4: r, g, b = t, p, v
    else: r, g, b = v, p, q
    return r, g, b

def gen_24_colors():
    colors = []
    for i in range(24):
        h = i / 24.0
        r, g, b = hsv_to_rgb(h, 1.0, 1.0)
        colors.append('#%02X%02X%02X' % (int(r*255), int(g*255), int(b*255)))
    return colors

COLORS24 = gen_24_colors()

def circ_step_distance(i, j, n=24):
    """以 15° 为单位的环形步数（1步=15°，2步=30°，…）"""
    d = abs(i - j)
    return min(d, n - d)

# ==================== 构造 516 个刺激并分 4 组 ====================
def build_stim_groups_4():
    """
    1) 24 色两两无序组合 C(24,2)=276
    2) 找出相邻 15°（步数=1）的 24 对与 30°（步数=2）的 24 对，共 48 对
    3) 这 48 对各自出现 6 次（= 原 1 次 + 额外复制 5 次）
       => 总量 = 276 + 48*5 = 516
    4) 打乱后平均分成 4 组（尽量均匀）
    """
    all_pairs_idx = list(itertools.combinations(range(24), 2))  # [(i,j), ...] i<j
    # 基础 276
    stimuli_idx = list(all_pairs_idx)

    # 挑出 15° 和 30° 的 48 对
    near_pairs = [(i, j) for (i, j) in all_pairs_idx if circ_step_distance(i, j) in (1, 2)]

    # 将这 48 对额外复制 5 次（总共 6 次出现）
    for _ in range(5):
        stimuli_idx.extend(near_pairs)

    # 校验总量是否为 516
    # print("Total stimuli:", len(stimuli_idx))  # 调试时可打开

    # 打乱并分 4 组
    random.shuffle(stimuli_idx)
    total = len(stimuli_idx)  # 516
    base = total // 4         # 129
    rem = total % 4           # 0
    groups = []
    start = 0
    for g in range(4):
        size = base + (1 if g < rem else 0)
        groups.append(stimuli_idx[start:start+size])
        start += size

    # 转 HEX 颜色
    groups_hex = []
    for g in groups:
        groups_hex.append([(COLORS24[i], COLORS24[j]) for (i, j) in g])
    return groups_hex  # 列表长度=4

STIM_GROUPS = build_stim_groups_4()

# ==================== CSV 写入工具 ====================
def append_csv_row(path, fieldnames, row_dict):
    newfile = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        if newfile:
            w.writeheader()
        w.writerow(row_dict)

# ==================== 页面 1：欢迎（文字） ====================
@app.route("/", methods=["GET", "POST"])
def page1_welcome():
    if request.method == "POST":
        return redirect(url_for("page2_id"))
    return render_template("page1_welcome.html")

# ==================== 页面 2：输入被试编号 → 选 1/4 组 ====================
def pid_to_group_index_mod4(pid: str) -> int:
    """
    提取被试号中的数字作为整数对 4 取余；如果没有数字，使用 md5(pid) 的整数对 4 取余。
    返回 0..3
    """
    digits = "".join(ch for ch in pid if ch.isdigit())
    if digits:
        return int(digits) % 4
    h = hashlib.md5(pid.encode("utf-8")).hexdigest()
    return int(h, 16) % 4

@app.route("/id", methods=["GET", "POST"])
def page2_id():
    if request.method == "POST":
        pid = (request.form.get("pid") or "").strip()
        if not pid:
            return render_template("page2_id.html", error="请填写被试编号")
        session["pid"] = pid

        # 根据被试号分到 4 组中的一组（不显示给被试）
        gidx = pid_to_group_index_mod4(pid)

        # 复制该组并打乱该被试的呈现顺序；并附上 trial_id
        trials = STIM_GROUPS[gidx][:]
        random.shuffle(trials)
        session["trials"] = [{"trial_id": i+1, "left": t[0], "right": t[1]} for i, t in enumerate(trials)]

        return redirect(url_for("page3_exp"))
    return render_template("page2_id.html")

# ==================== 页面 3：主实验（10 分制，初始不选） ====================
@app.route("/exp")
def page3_exp():
    if "pid" not in session:
        return redirect(url_for("page2_id"))
    return render_template("page3_exp.html")

@app.route("/trials")
def get_trials():
    return jsonify({"trials": session.get("trials", [])})

@app.route("/submit", methods=["POST"])
def submit():
    pid = session.get("pid", "")
    payload = request.json or {}
    append_csv_row(
        "data/results.csv",
        fieldnames=["time", "pid", "trial_id", "color_left", "color_right", "rating", "rt_ms", "ua"],
        row_dict={
            "time": datetime.now().isoformat(timespec="seconds"),
            "pid": pid,
            "trial_id": payload.get("trial_id"),
            "color_left": payload.get("left"),
            "color_right": payload.get("right"),
            "rating": payload.get("rating"),           # 0-10 整数
            "rt_ms": payload.get("rt_ms"),
            "ua": request.headers.get("User-Agent", "")[:256]
        }
    )
    return jsonify({"ok": True})

# ==================== 页面 4：感谢 & 留手机号 ====================
@app.route("/thanks")
def page4_thanks():
    if "pid" not in session:
        return redirect(url_for("page2_id"))
    return render_template("page4_thanks.html", pid=session.get("pid"))

@app.route("/save_phone", methods=["POST"])
def save_phone():
    pid = session.get("pid", "")
    phone = (request.form.get("phone") or "").strip().replace(" ", "")
    append_csv_row(
        "data/phone.csv",
        fieldnames=["time", "pid", "phone"],
        row_dict={"time": datetime.now().isoformat(timespec="seconds"), "pid": pid, "phone": phone}
    )
    session.pop("trials", None)  # 可选
    return redirect(url_for("close_page"))

@app.route("/close")
def close_page():
    return """
<!doctype html><meta charset="utf-8">
<title>完成</title>
<p>数据已提交，正在尝试关闭页面……</p>
<script>
try { window.close(); } catch(e) {}
setTimeout(function(){
  document.body.innerHTML = '<p>若页面未自动关闭，请手动关闭该标签页。</p>';
}, 600);
</script>
"""

@app.get("/healthz")
def healthz():
    return "ok", 200

if __name__ == "__main__":
    app.run(debug=True)