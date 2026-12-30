"""Deterministic projection of the private growth event log."""
import copy
import hashlib
import json
import math
import re
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = "Asia/Shanghai"
TOPICS = ["数组与二分", "链表栈队列", "树、堆与图", "哈希字符串", "递归与回溯", "动态规划"]
CHECKS = [
    [],
    ["英文自我介绍", "澄清与口述", "行为面试", "项目深挖", "动机与反问"],
    ["了解流程", "对比公开面经", "归纳追问", "整理易错点", "复述应对策略"],
    ["经历与分工", "项目指标", "英文初稿", "岗位匹配", "审阅定稿"],
    ["完整限时模拟", "无提示编码过测", "英文说明复杂度", "变体追问", "复盘重测"],
    ["复杂度与二分", "链表递归排序", "栈队列哈希堆", "树与图遍历", "回溯", "动态规划",
     "双指针与滑窗", "图进阶", "机器学习指标", "项目原理与验证"],
]
LEGACY = dict(minutes=[25, 10], daily=[1, 1, 1], google=[45, 10, 5, 10, 15, 15],
               bass=[25, 20, 20, 15, 20], credits=[0, 10, 30, 70, 100],
               questions=250, independent=250, expression=10, actions=20,
               song="", bpm=0, recording="",
               goals=[dict(name="运动体能", unit="公里", goal=30, note="单次骑行距离"),
                      dict(name="日语交流", unit="分钟", goal=10, note="连续日语对话时长")])
DEFAULT = dict(LEGACY, mix=[25, 35, 40], courses=["C001"], tracks=[], fitness=False, jlpt=True)
SPORTS = {"walk": "步行", "run": "跑步", "ride": "骑行", "swim": "游泳",
          "strength": "力量训练", "other": "其他运动"}
UNITS = {"km": "公里", "min": "分钟", "steps": "步", "reps": "次", "m": "米"}


class Conflict(ValueError):
    pass


def today():
    return datetime.now(ZoneInfo(TZ)).date().isoformat()


def require(test, message="事件内容无效"):
    if not test:
        raise ValueError(message)


def string(s, maximum=120, empty=False):
    require(isinstance(s, str) and len(s) <= maximum and (empty or s.strip())
            and all(c.isprintable() or c in "\u200b\u200c\u200d\ufeff" for c in s), "文字为空、过长或格式有误")
    return s.strip()


def integer(n, low=0, high=1440):
    require(type(n) is int and low <= n <= high, f"请填写 {low} 至 {high} 的整数")
    return n


def numeric(n, low=0):
    require(type(n) in (float, int) and low <= n <= 9999999 and math.isfinite(n), "数值无效")
    return n


def day_key(k):
    require(isinstance(k, str) and len(k) == 10 and date.fromisoformat(k).isoformat() == k, "日期无效")
    return k


def fields(obj, names):
    require(isinstance(obj, dict) and set(obj) <= set(names.split()), "包含非结构化或未知字段")
    return obj


def clean(name):
    s = " ".join(re.sub(r"[\u200b-\u200d\ufeff]", "", name).lower().split())
    return {"closet in sorted array": "closest in sorted array",
            "max product of cutting a rope": "max product of cutting rope"}.get(s, s)


def key_for(name):
    key = clean(string(name))
    require(key, "题名不能为空")
    return "q-" + hashlib.sha256(key.encode()).hexdigest()[:20]


def load_bank(path):
    groups = json.loads(path.read_text(encoding="utf-8"))
    require(type(groups) is list and len(groups) == len(TOPICS), "题库须包含六个主题")
    candidates = {}
    for index, group in enumerate(groups):
        require(type(group) is list, "主题须为题名列表")
        for name in group:
            title = string(name)
            key = key_for(title)
            require(key not in candidates, "题库中有重复题名或别名")
            candidates[key] = (title, index)
    return candidates


CANDIDATES = load_bank(Path(__file__).with_name("bank.json"))
HINTS = [r"数组|二分|排序|binary search|sort|array", r"链表|队列|栈|linked list|queue|stack",
         r"树|堆|图|拓扑|tree|graph|heap|bfs|top k", r"哈希|滑窗|字符串|string|hash",
         r"回溯|递归|子集|排列|subsets|permutations|backtrack", r"动态规划|背包|\bdp\b"]


def classify(name):
    return next((i for i, pattern in enumerate(HINTS) if re.search(pattern, name, re.I)), -1)


def validate_config(patch):
    fields(patch, " ".join(DEFAULT))
    for k, value in patch.items():
        if k in ("fitness", "jlpt"):
            require(type(value) is bool)
        elif k in ("courses", "tracks"):
            require(type(value) is list and len(value) <= 180)
            require(k != "courses" or value, "请保留至少一本目标教材")
            for code in value:
                require(re.fullmatch(("C" if k == "courses" else "S") + r"[0-9]{3,5}", code))
            require(len(set(value)) == len(value), "目标编号重复")
        elif k in ("daily", "minutes", "bass", "google", "credits", "mix"):
            require(isinstance(value, list) and len(value) == len(DEFAULT[k]))
            for n in value:
                integer(n, 1 if k == "minutes" else 0, 1440 if k == "minutes" else 100)
            if k == "credits":
                require(sorted(set(value)) == value and value[0] == 0 and value[-1] == 100, "阶段须从 0 严格递增至 100")
            if k in ("google", "bass", "mix"):
                require(sum(value) == 100, "权重之和须为 100")
                if k == "mix":
                    require(min(value) > 0, "教材、曲库、能力权重均须大于零")
            if k == "daily":
                require(sum(value), "当日权重不能全为零")
        elif k in ("song", "recording"):
            string(value, 180, True)
        elif k == "goals":
            require(type(value) is list and len(value) == 2)
            for goal in value:
                fields(goal, "name note unit goal")
                string(goal["name"], 5)
                string(goal["note"], 80)
                string(goal["unit"], 6)
                numeric(goal["goal"], .0001)
        else:
            integer(value, 0 if k == "bpm" else 1, 100000)


def envelope(e):
    fields(e, "id date timezone source practice_id question_id minutes stage kind data")
    for field in ("id", "practice_id", "source"):
        require(re.fullmatch(r"[\w.:-]{1,96}", e[field]), "事件、练习或来源 ID 无效")
    day_key(e["date"])
    require(e["timezone"] == TZ, "时区须为 Asia/Shanghai")
    integer(e["minutes"])
    integer(e["stage"], 0, 4)
    string(e["question_id"], 96, True)
    require(isinstance(e["data"], dict))
    for k in ("verified", "mistake", "confirmed"):
        if k in e["data"]:
            require(type(e["data"][k]) is bool)
    if e["kind"] not in ("practice", "correct"):
        require(not e["stage"])
    if e["kind"] not in ("practice", "minutes", "correct"):
        require(not e["minutes"])
    if e["kind"] not in ("practice", "assign", "merge", "correct"):
        require(not e["question_id"])
    return e


def blank_day():
    return dict(study=0, bass=0, out=False)


def make_question(name, topic, candidate=False):
    return dict(name=name, topic=topic, candidate=candidate, number="", tags=[], stage=0,
                first=None, attempts=0, review=False, pending=0, last=None)


def ratio(n, goal):
    return min(Fraction(1), Fraction(str(n)) / Fraction(str(goal)))


def weighted(parts, weights):
    return sum(x * w for x, w in zip(parts, weights)) * 100 / sum(weights)


def active_events(events):
    """An undo is itself reversible. Keep original IDs reserved after undo."""
    disabled = set()
    active = []
    for e in reversed(events):
        if e["id"] in disabled:
            continue
        if e["kind"] == "undo":
            disabled.add(e["data"]["target"])
        else:
            active.append(e)
    # Reapply corrections in the original positions so subsequent totals still win.
    overrides = {}
    effective = []
    for e in active:
        if e["kind"] == "correct":
            d = fields(e["data"], "target verified mistake")
            require(type(d.get("verified")) is bool and type(d.get("mistake")) is bool)
            overrides.setdefault(d["target"], e)
        else:
            edit = overrides.pop(e["id"], None)
            if edit:
                require(e["kind"] == "practice" and e["question_id"] == edit["question_id"], "需更正原题记录")
                e = dict(e, stage=edit["stage"], minutes=edit["minutes"], date=edit["date"],
                         data=dict(e["data"], verified=edit["data"]["verified"],
                                   mistake=edit["data"]["mistake"]))
            effective.append(e)
    require(not overrides, "请先撤销关联的更正记录")
    return list(reversed(effective)), disabled


class Ledger:
    def __init__(self, events, candidates=CANDIDATES):
        self.config = DEFAULT.copy()
        self.versions = [{"id": "v1", "config": LEGACY}, {"id": "v2", "config": self.config}]
        self.days = {}
        self.checks = [[False] * len(row) for row in CHECKS]
        self.expression_seen = False
        self.levels = [None] * 5
        self.evidence = [""] * 5
        self.actual = [None, None]
        self.resources = {"C001": dict(code="C001", title="贝斯教材 1",
                                       done=0, total=None)}
        self.sports = []
        self.exams = []
        self.questions = {k: make_question(n, i, True) for k, (n, i) in candidates.items()}
        self.aliases = {}
        self.practices = []
        self.events, self.disabled = active_events(events)
        self.snapshot = False
        self.can_migrate = all(e["kind"] == "tracklist" for e in events)
        for e in self.events:
            self.apply(e)
        # Resolve mappings before scoring, including attempts made prior to a merge.
        self.daily_ids = {}
        self.daily_pass = {}
        for e, key in sorted(self.practices, key=lambda pair: pair[0]["date"]):
            self.record_practice(e, key)

    def record_practice(self, e, key):
        key = self.resolve(key)
        q = self.questions[key]
        stage, when = e["stage"], e["date"]
        if stage == 3:
            q["first"] = min(q["first"] or when, when)
        if stage == 4:
            require(q["first"] and when > q["first"], "复测须晚于首次独立通过日，请先核对相关记录")
        q["stage"] = max(stage, q["stage"])
        q["attempts"] += 1
        if stage >= 3:
            if stage >= q["pending"]:
                q["pending"] = 0
            self.daily_pass.setdefault(when, set()).add(key)
        self.daily_ids.setdefault(when, set()).add(key)
        if when >= (q["last"] or ""):
            q["review"] = stage < 3 or e["data"].get("mistake", False)
            q["last"] = when

    def append_view(self, e):
        """Copy only affected projection fields. Return None for journal-wide edits."""
        kind, when = e["kind"], e["date"]
        if kind not in ("minutes", "outside", "practice", "bass", "check"):
            return None
        new = copy.copy(self)
        new.can_migrate = False
        if kind in ("minutes", "outside", "practice"):
            new.days = self.days.copy()
            new.days[when] = self.days.get(when, blank_day()).copy()
        if kind == "practice":
            new.questions = {k: q.copy() for k, q in self.questions.items()}
            new.aliases = self.aliases.copy()
            new.daily_ids = self.daily_ids.copy()
            new.daily_pass = self.daily_pass.copy()
            for table in (new.daily_ids, new.daily_pass):
                if when in table:
                    table[when] = table[when].copy()
            new.practices = []
        elif kind == "bass":
            new.levels = self.levels.copy()
            new.evidence = self.evidence.copy()
        elif kind == "check":
            new.checks = [row.copy() for row in self.checks]
        new.apply(e)
        if kind == "practice":
            new.record_practice(*new.practices[0])
        return new

    def resolve(self, key):
        while key in self.aliases:
            key = self.aliases[key]
        return key

    def version(self, eid, patch):
        validate_config(patch)
        self.config = {**self.config, **patch}
        self.versions.append(dict(id=eid, config=self.config))

    def question(self, e, data):
        name = string(data["name"])
        key = self.resolve(e["question_id"] or key_for(name))
        by_name = self.resolve(key_for(name))
        numbered = next((k for k,q in self.questions.items()
                         if q["number"] and q["number"].casefold() == name.casefold()), None)
        if numbered and by_name not in self.questions and key == by_name:
            key = numbered
        require(key in self.questions or key == by_name, "未知题号，请先绑定题名")
        require(key == by_name or by_name not in self.questions, "题名与题号指向不同题，请先合并")
        if key != by_name:
            self.aliases[by_name] = key
        if key not in self.questions:
            self.questions[key] = make_question(name, classify(name))
        q = self.questions[key]
        if "topic" in data:
            q["topic"] = integer(data["topic"], -1, 5)
        if "tags" in data:
            require(type(data["tags"]) is list and len(data["tags"]) <= 12)
            q["tags"] = [string(t, 24) for t in data["tags"]]
        if "number" in data:
            num = string(data["number"], 40, True)
            require(not num or re.fullmatch(r"[\w.-]+", num), "正式题号格式有误")
            require(not num or not any(v["number"].casefold() == num.casefold() and k != key
                                       for k, v in self.questions.items()), "这个题号已有记录，请先映射到原题")
            q["number"] = num
        return key

    def resource(self, d):
        fields(d, "code title done total verified")
        code = string(d["code"], 6)
        require(re.fullmatch(r"[CSB][0-9]{3,5}", code), "教材 C、歌曲 S、书目 B 加 3 至 5 位数字")
        old = self.resources.get(code, {})
        title = string(d.get("title", old.get("title", "")), 90, True)
        if title:
            require(not any(k != code and k[0] == code[0] and v["title"].casefold() == title.casefold()
                            for k, v in self.resources.items()), "名称已有编号，请核对")
        if code.startswith("C"):
            total = integer(d["total"], 1, 9999)
            done = integer(d["done"], 0, total)
            require(not old.get("total") or total == old["total"], "教材总单元数不一致，请先核对")
        else:
            require("total" not in d)
            total, done = 1, integer(d["done"], 0, 1)
        require(not done or d.get("verified") is True, "请先确认完成情况")
        self.resources[code] = dict(code=code, title=title, total=total,
                                    done=max(done, old.get("done", 0)))

    def apply(self, e):
        d, mode, when = e["data"], e["kind"], e["date"]
        if mode in ("practice", "assign"):
            fields(d, "name topic number tags" + (" verified mistake" if mode == "practice" else ""))
            key = self.question(e, d)
            if mode == "practice":
                require(e["stage"] >= 1 and type(d.get("mistake", False)) is bool)
                if e["stage"] >= 3:
                    require(d.get("verified") is True, "请确认无提示、独立过测，并能解释复杂度和边界")
                self.practices.append((e, key))
                self.days.setdefault(when, blank_day())["study"] += e["minutes"]
        elif mode == "merge":
            fields(d, "into")
            src, dst = self.resolve(e["question_id"]), self.resolve(d["into"])
            require(src != dst and src in self.questions and dst in self.questions, "映射目标无效")
            old, new = self.questions[src], self.questions[dst]
            require(not old["candidate"], "请将自定义题映射到候选题，保留原题库")
            require(not old["number"] or not new["number"] or old["number"] == new["number"], "请先核对正式题号")
            new["number"] = new["number"] or old["number"]
            new["tags"] = sorted(set(old["tags"] + new["tags"]))
            new["pending"] = max(old["pending"], new["pending"])
            if old["stage"]:
                new["stage"] = max(old["stage"], new["stage"])
                new["attempts"] += old["attempts"]
            self.aliases[src] = dst
            del self.questions[src]
        elif mode == "minutes":
            fields(d, "activity mode")
            require(d["activity"] in ("study", "bass") and d["mode"] in ("add", "set"))
            day = self.days.setdefault(when, blank_day())
            k = d["activity"]
            day[k] = e["minutes"] + (day[k] if d["mode"] == "add" else 0)
        elif mode == "outside":
            fields(d, "value")
            require(type(d["value"]) is bool)
            self.days.setdefault(when, blank_day())["out"] = d["value"]
        elif mode == "check":
            fields(d, "module item value verified")
            i = integer(d["module"], 1, 5)
            j = integer(d["item"], 0, len(CHECKS[i]) - 1)
            require(type(d["value"]) is bool)
            if i == 5 and d["value"]:
                require(d.get("verified") is True, "概念需无提示讲清且通过自测")
            self.checks[i][j] = d["value"]
            self.expression_seen |= i in (1, 4)
        elif mode == "bass":
            fields(d, "index level evidence")
            i = integer(d["index"], 0, 4)
            self.levels[i] = None if d["level"] is None else integer(d["level"], 0, 5)
            self.evidence[i] = string(d.get("evidence", ""), 240, True)
        elif mode == "resource":
            self.resource(d)
        elif mode == "tracklist":
            # Keep song order and target membership together in one reversible event.
            fields(d, "tracks")
            tracks = d["tracks"]
            require(type(tracks) is list and 1 <= len(tracks) <= 180)
            codes = []
            for item in tracks:
                fields(item, "code title")
                code, title = string(item["code"], 6), string(item["title"], 90)
                require(re.fullmatch(r"S[0-9]{3,5}", code), "曲目编号无效")
                known = self.resources.get(code, {}).get("title")
                require(not known or known == title, "曲目编号已使用，请核对")
                self.resource(dict(code=code, title=title, done=0))
                codes.append(code)
            self.version(e["id"], dict(tracks=codes))
        elif mode == "sport":
            fields(d, "activity unit actual")
            require(d["activity"] in SPORTS and d["unit"] in UNITS)
            numeric(d["actual"])
            self.sports.append(dict(date=when, **d))
        elif mode == "n2":
            fields(d, "scores official")
            require(type(d["official"]) is bool and type(d["scores"]) is list and len(d["scores"]) == 3)
            scores = [integer(x, 0, 60) for x in d["scores"]]
            self.exams.append(dict(date=when, scores=scores, official=d["official"],
                                   passed=sum(scores) >= 90 and min(scores) >= 19))
        elif mode == "goal":
            fields(d, "index goal actual confirmed")
            i = integer(d["index"], 0, 1)
            if "goal" in d and (d["goal"] != self.config["goals"][i] or
                                (not i and not self.config["fitness"]) or (i and self.config["jlpt"])):
                require(d.get("confirmed") is True, "更换目标请核对单位与实测值")
                goals = self.config["goals"].copy()
                goals[i] = d["goal"]
                self.version(e["id"], dict(goals=goals, **({"jlpt":False} if i else {"fitness":True})))
            self.actual[i] = None if d["actual"] is None else numeric(d["actual"])
        elif mode == "config":
            require("goals" not in d and d, "请在个人目标中修改单位及实测值")
            self.version(e["id"], d)
        elif mode == "snapshot":
            self.migrate(e)
        else:
            raise ValueError("未知事件类型")

    def migrate(self, e):
        d = fields(e["data"], "days tasks bass checks goals")
        first_record = next(x for x in self.events if x["kind"] != "tracklist")
        require(not self.snapshot and first_record == e, "快照只允许导入空白个人库一次")
        self.snapshot = True
        require(type(d["days"]) is dict and type(d["tasks"]) is list)
        for k, day in d["days"].items():
            fields(day, "study bass out")
            require(type(day["out"]) is bool and day_key(k) <= e["date"])
            self.days[k] = dict(study=integer(day["study"], 0, 100000),
                                bass=integer(day["bass"], 0, 100000), out=day["out"])
        require(type(d["bass"]) is list and type(d["checks"]) is list)
        require(len(d["bass"]) == 5 and len(d["checks"]) == 6)
        self.levels = [None if v is None else integer(v, 0, 5) for v in d["bass"]]
        for i, row in enumerate(d["checks"]):
            require(isinstance(row, list) and len(row) == len(CHECKS[i]) and all(type(v) is bool for v in row))
            self.checks[i] = row
        self.expression_seen = any(self.checks[1] + self.checks[4])
        if "goals" in d:
            goals = []
            for i, goal in enumerate(d["goals"]):
                fields(goal, "name note unit goal done")
                goals.append({k: goal[k] for k in ("name", "unit", "note", "goal")})
                self.actual[i] = None if goal["done"] is None else numeric(goal["done"])
            self.version(e["id"], dict(goals=goals, fitness=True, jlpt=False))
        for task in d["tasks"]:
            fields(task, "name s topic")
            key = self.question(e, task)
            q = self.questions[key]
            s = integer(task["s"], 0, 4)
            if s >= 3:
                # The preview lacks independent-pass dates and retest evidence.
                q["pending"] = max(s, q["pending"])
            elif s:
                q["stage"] = max(s, q["stage"])
                q["attempts"] = 1
                q["review"] = True

    def view(self, when):
        c = self.config
        day = self.days.get(when, blank_day())
        parts = [ratio(day["study"], c["minutes"][0]), ratio(day["bass"], c["minutes"][1]), int(day["out"])]
        daily = weighted(parts, c["daily"])
        qs = self.questions
        played = [q for q in qs.values() if q["stage"]]
        passed = sum(q["stage"] >= 3 for q in played)
        score = lambda q: c["credits"][q["stage"]]
        modules = [ratio(sum(map(score, played)), c["questions"] * 100)]
        modules.extend(ratio(sum(row), len(row)) for row in self.checks[1:])
        google = weighted(modules, c["google"])
        measured = sum(n is not None for n in self.levels)
        skills = weighted([ratio(n or 0, 5) for n in self.levels], c["bass"]) if measured else None
        # Untested components contribute nothing, without shrinking the denominator.
        courses = [self.resources.get(k, {}) for k in c["courses"]]
        chapters = sum((ratio(r["done"], r["total"]) for r in courses if r.get("total")), Fraction())
        course_score = 100 * chapters / len(courses) if any(r.get("total") for r in courses) else None
        finished = sum(self.resources.get(k, {}).get("done", 0) for k in c["tracks"])
        track_score = 100 * ratio(finished, len(c["tracks"])) if c["tracks"] else None
        parts = [course_score, track_score, skills]
        bass = sum((p or 0)*w for p,w in zip(parts,c["mix"])) / 100 if any(p is not None for p in parts) else None
        books = [r for k,r in self.resources.items() if k.startswith("B")]
        recent = [str(date.fromisoformat(when) - timedelta(days=i)) for i in range(30)]
        outings = [sum(bool(self.days.get(k, {}).get("out")) for k in recent[:n]) for n in (7,30)]
        topics = []
        for i in range(6):
            group = [q for q in qs.values() if q["topic"] == i]
            done = [q for q in group if q["stage"]]
            n = len(done)
            topics.append(dict(name=TOPICS[i], n=n, total=len(group),
                               passed=sum(q["stage"] >= 3 for q in done),
                               retested=sum(q["stage"] == 4 for q in done),
                               coverage=100 * n / len(group) if group else None,
                               value=sum(map(score, done)) / n if n else None))
        actions = sum(any(d.values()) for d in self.days.values())
        expression = sum(self.checks[1] + self.checks[4])
        personal = [
            dict(name="算法解题", done=passed if played else None, goal=c["independent"]),
            dict(name="面试表达", done=expression if self.expression_seen else None, goal=c["expression"]),
            dict(name="贝斯演奏", done=measured, goal=5),
            *[dict(name=g["name"], done=v, goal=g["goal"]) for g, v in zip(c["goals"], self.actual)],
            dict(name="行动积累", done=actions if self.days else None, goal=c["actions"])]
        if not c["fitness"]:
            personal[3] = dict(name="运动体能", done=None, goal=None)
        exam = max(reversed(self.exams), key=lambda x: (x["official"] and x["passed"], x["date"]), default=None)
        if c["jlpt"]:
            personal[4] = dict(name="日语 N2", done=sum(exam["scores"]) if exam else None, goal=180)
        for i, row in enumerate(personal):
            value = bass if i == 2 else (None if row["done"] is None else 100 * ratio(row["done"], row["goal"]))
            if i == 4 and c["jlpt"] and exam:
                # A personal readiness measure, not a predicted JLPT scaled score.
                value = 100 * min(ratio(sum(exam["scores"]), 90), ratio(min(exam["scores"]), 19))
            row["value"] = float(value) if value is not None else None
        return dict(date=when, timezone=TZ, day=day, days=self.days, questions=qs, aliases=self.aliases,
                    scores=[float(daily), float(google), float(bass) if bass is not None else None],
                    bassParts=[float(v) if v is not None else None for v in parts],
                    resources=self.resources, completedTracks=finished, outings=outings, canMigrate=self.can_migrate,
                    reading=[sum(r["done"] for r in books), len(books)], sports=self.sports,
                    sportsLabels=SPORTS, units=UNITS, exam=exam, exams=self.exams,
                    dayCount=len(self.daily_ids.get(when, ())), dayPassed=len(self.daily_pass.get(when, ())),
                    passed=passed, modules=[float(v * 100) for v in modules], checks=self.checks,
                    labels=CHECKS, levels=self.levels, evidence=self.evidence, config=c,
                    versions=self.versions, topics=topics, personal=personal)
